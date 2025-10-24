import os
from concurrent import futures
import logging

import grpc
import decision_engine_pb2 as pb2
import decision_engine_pb2_grpc as pb2_grpc
from signals_pb2 import LocationRequest, ZoneRequest  # type: ignore
import signals_pb2_grpc as signals_pb2_grpc  # type: ignore
from prometheus_client import Counter, Histogram, Gauge, start_http_server
import requests

from node_manager import NodeManager
from decision_logic import (
    CostWeights,
    WorkloadRequirements,
    can_accommodate_workload,
    select_optimal_node,
)


def _get_signals_stub():
    addr = os.getenv(
        "SUSTAINABILITY_SIGNALS_ADDR",
        "sustainability-signals.greenscale.svc.cluster.local:50053",
    )
    channel = grpc.insecure_channel(addr)
    return signals_pb2_grpc.SustainabilitySignalsStub(channel)


# Prometheus client metrics (exported on METRICS_PORT)
RPC_REQUESTS = Counter("decision_engine_rpc_requests_total", "Total RPC requests", ["method"]) 
RPC_ERRORS = Counter("decision_engine_rpc_errors_total", "Total RPC errors", ["method"]) 
RPC_LATENCY = Histogram("decision_engine_rpc_latency_seconds", "RPC latency in seconds", ["method"]) 
GAUGE_CARBON = Gauge("decision_engine_last_carbon_g_per_kwh", "Last observed carbon intensity (gCO2/kWh)")
GAUGE_TEMP = Gauge("decision_engine_last_zone_temperature_c", "Last observed zone temperature (C)")
GAUGE_CPU = Gauge("decision_engine_cluster_cpu_utilization_ratio", "Cluster CPU utilization (0-1)")
GAUGE_MEM = Gauge("decision_engine_cluster_memory_utilization_ratio", "Cluster memory utilization (0-1)")


def _start_metrics_server():
    mport = int(os.getenv("METRICS_PORT", "9000"))
    start_http_server(mport)
    logging.info("DecisionEngine metrics server on :%d", mport)


def _query_prometheus(promql: str) -> float | None:
    base = os.getenv(
        "PROMETHEUS_BASE_URL",
        "http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090",
    )
    try:
        r = requests.get(f"{base}/api/v1/query", params={"query": promql}, timeout=3)
        r.raise_for_status()
        data = r.json()["data"]["result"]
        if not data:
            return None
        # Expect a single scalar/vector; take first value[1]
        return float(data[0]["value"][1])
    except Exception as e:
        logging.warning("Prometheus query failed: %s", e)
        return None


class DecisionEngineServicer(pb2_grpc.DecisionEngineServicer):
    def __init__(self):
        self.node_manager = NodeManager()
        self.cost_weights = CostWeights()
        logging.info(
            f"DecisionEngine initialized with weights: "
            f"energy={self.cost_weights.energy}, wakeup={self.cost_weights.wakeup}, "
            f"thermal={self.cost_weights.thermal}, renewable={self.cost_weights.renewable}"
        )

    def GetOptimalNode(self, request, context):  # noqa: N802 (gRPC naming)
        RPC_REQUESTS.labels("GetOptimalNode").inc()
        with RPC_LATENCY.labels("GetOptimalNode").time():
            logging.info(
                f"GetOptimalNode request: namespace={request.namespace}, "
                f"pod={request.pod_name}, resources={dict(request.resource_requests)}"
            )

            # Parse resource requirements from request
            try:
                workload = self._parse_workload_requirements(request)
            except ValueError as e:
                logging.error(f"Invalid resource requirements: {e}")
                RPC_ERRORS.labels("GetOptimalNode").inc()
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details(f"Invalid resource requirements: {e}")
                return pb2.NodePlacementResponse()

            # Fetch sustainability signals (for context and metrics)
            carbon_intensity = None
            thermal_data = None
            location = os.getenv("DEFAULT_LOCATION", "local")
            zone = os.getenv("DEFAULT_ZONE", "z0")

            try:
                stub = _get_signals_stub()
                ci = stub.GetCarbonIntensity(LocationRequest(location=location))
                th = stub.GetThermalData(ZoneRequest(zone=zone))
                carbon_intensity = ci.grams_co2_per_kwh
                GAUGE_CARBON.set(carbon_intensity)
                GAUGE_TEMP.set(th.temperature_c)
                logging.debug(
                    f"Sustainability signals: {carbon_intensity} gCO2/kWh, "
                    f"{th.temperature_c}C@{zone}"
                )
            except Exception as e:
                logging.warning(f"Failed to fetch sustainability signals: {e}")

            # Fetch all candidate nodes
            try:
                candidates = self.node_manager.get_all_candidates()
            except Exception as e:
                logging.error(f"Failed to fetch node candidates: {e}")
                RPC_ERRORS.labels("GetOptimalNode").inc()
                context.set_code(grpc.StatusCode.INTERNAL)
                context.set_details(f"Failed to fetch node data: {e}")
                return pb2.NodePlacementResponse()

            if not candidates:
                logging.warning("No nodes registered in cluster")
                RPC_ERRORS.labels("GetOptimalNode").inc()
                context.set_code(grpc.StatusCode.FAILED_PRECONDITION)
                context.set_details("No nodes available in cluster")
                return pb2.NodePlacementResponse()

            # Filter candidates that can accommodate the workload
            valid_candidates = [
                node for node in candidates
                if can_accommodate_workload(node, workload)
            ]

            if not valid_candidates:
                logging.warning(
                    f"No nodes can accommodate workload: "
                    f"cpu={workload.cpu_cores} cores, mem={workload.memory_gb} GB"
                )
                RPC_ERRORS.labels("GetOptimalNode").inc()
                context.set_code(grpc.StatusCode.RESOURCE_EXHAUSTED)
                context.set_details(
                    f"Insufficient cluster capacity for workload "
                    f"(cpu={workload.cpu_cores}, mem={workload.memory_gb}GB)"
                )
                return pb2.NodePlacementResponse()

            # Select optimal node using cost function
            optimal = select_optimal_node(
                valid_candidates,
                workload,
                self.cost_weights,
                thermal_data=thermal_data,
                carbon_intensity=carbon_intensity,
            )

            if not optimal:
                logging.error("select_optimal_node returned None despite valid candidates")
                RPC_ERRORS.labels("GetOptimalNode").inc()
                context.set_code(grpc.StatusCode.INTERNAL)
                context.set_details("Internal error in node selection")
                return pb2.NodePlacementResponse()

            # Build response with reason
            reason = self._build_placement_reason(
                optimal,
                workload,
                len(valid_candidates),
                carbon_intensity,
            )

            logging.info(f"Selected node: {optimal.node_id} ({reason})")
            return pb2.NodePlacementResponse(
                node_name=optimal.node_id,
                reason=reason,
            )

    def _parse_workload_requirements(self, request) -> WorkloadRequirements:
        """
        Parse resource requirements from PodPlacementRequest.

        Expected resource_requests format:
        - "cpu": "2" or "2000m" (millicores)
        - "memory": "4Gi" or "4096Mi"

        Returns:
            WorkloadRequirements object

        Raises:
            ValueError: If resource format is invalid
        """
        resources = request.resource_requests

        # Parse CPU (in cores)
        cpu_str = resources.get("cpu", "0")
        if cpu_str.endswith("m"):
            # Millicores (e.g., "500m" = 0.5 cores)
            cpu_cores = float(cpu_str[:-1]) / 1000.0
        else:
            cpu_cores = float(cpu_str)

        # Parse memory (in GB)
        mem_str = resources.get("memory", "0")
        if mem_str.endswith("Gi"):
            memory_gb = float(mem_str[:-2])
        elif mem_str.endswith("Mi"):
            memory_gb = float(mem_str[:-2]) / 1024.0
        elif mem_str.endswith("G"):
            memory_gb = float(mem_str[:-1])
        elif mem_str.endswith("M"):
            memory_gb = float(mem_str[:-1]) / 1024.0
        else:
            # Assume bytes
            memory_gb = float(mem_str) / (1024 ** 3)

        if cpu_cores <= 0 or memory_gb <= 0:
            raise ValueError(
                f"Invalid resource requirements: cpu={cpu_cores}, memory={memory_gb}GB"
            )

        return WorkloadRequirements(cpu_cores=cpu_cores, memory_gb=memory_gb)

    def _build_placement_reason(
        self,
        node,
        workload: WorkloadRequirements,
        num_candidates: int,
        carbon_intensity: float = None,
    ) -> str:
        """Build human-readable reason for placement decision."""
        parts = [
            f"cost-optimal ({num_candidates} candidates)",
            f"state={node.power_state}",
            f"zone={node.zone}",
        ]

        if carbon_intensity:
            parts.append(f"carbon={carbon_intensity:.1f}gCO2/kWh")

        return ", ".join(parts)


def serve():
    logging.basicConfig(level=logging.INFO)
    _start_metrics_server()
    port = int(os.getenv("PORT", "50051"))
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    pb2_grpc.add_DecisionEngineServicer_to_server(DecisionEngineServicer(), server)
    server.add_insecure_port(f"[::]:{port}")
    logging.info("DecisionEngine gRPC server listening on port %d", port)
    server.start()
    server.wait_for_termination()


if __name__ == "__main__":
    serve()
