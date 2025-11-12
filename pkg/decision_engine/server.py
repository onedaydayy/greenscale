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
from grpc_health.v1 import health
from grpc_health.v1 import health_pb2
from grpc_health.v1 import health_pb2_grpc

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


def _get_consolidation_stub():
    """Get consolidation engine gRPC stub (optional integration)."""
    addr = os.getenv(
        "CONSOLIDATION_ENGINE_ADDR",
        "consolidation-engine.greenscale.svc.cluster.local:50052",
    )
    channel = grpc.insecure_channel(addr)
    
    # Import consolidation engine proto (optional dependency)
    try:
        import consolidation_engine_pb2_grpc as ce_pb2_grpc
        return ce_pb2_grpc.ConsolidationEngineStub(channel)
    except ImportError:
        logging.warning("Consolidation engine proto not available, integration disabled")
        return None


# Prometheus client metrics (exported on METRICS_PORT)
RPC_REQUESTS = Counter("decision_engine_rpc_requests_total", "Total RPC requests", ["method"]) 
RPC_ERRORS = Counter("decision_engine_rpc_errors_total", "Total RPC errors", ["method"]) 
RPC_LATENCY = Histogram("decision_engine_rpc_latency_seconds", "RPC latency in seconds", ["method"]) 
GAUGE_CARBON = Gauge("decision_engine_last_carbon_g_per_kwh", "Last observed carbon intensity (gCO2/kWh)")
GAUGE_TEMP = Gauge("decision_engine_last_zone_temperature_c", "Last observed zone temperature (C)")
GAUGE_CPU = Gauge("decision_engine_cluster_cpu_utilization_ratio", "Cluster CPU utilization (0-1)")
GAUGE_MEM = Gauge("decision_engine_cluster_memory_utilization_ratio", "Cluster memory utilization (0-1)")

# Consolidation Engine integration metrics (optional)
CONSOLIDATION_NOTIFICATIONS = Counter("decision_engine_consolidation_notifications_total", "Placement notifications sent to consolidation engine", ["status"])
CONSOLIDATION_INTEGRATION_HEALTH = Gauge("decision_engine_consolidation_integration_health", "Consolidation engine integration health (1=healthy, 0=unhealthy)")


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
        
        # Consolidation engine integration (optional)
        self.consolidation_integration_enabled = os.getenv(
            "CONSOLIDATION_INTEGRATION_ENABLED", "false"
        ).lower() == "true"
        
        logging.info(
            f"DecisionEngine initialized with weights: "
            f"energy={self.cost_weights.energy}, wakeup={self.cost_weights.wakeup}, "
            f"thermal={self.cost_weights.thermal}, renewable={self.cost_weights.renewable}, "
            f"consolidation_integration={self.consolidation_integration_enabled}"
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

            # Fetch per-node sustainability signals for valid candidates
            # Build maps of node_id -> thermal/carbon data for each unique location/hvac_zone
            node_thermal_map = {}  # node_id -> temperature_c
            node_carbon_map = {}   # node_id -> grams_co2_per_kwh

            # Track unique locations and hvac_zones to minimize API calls
            location_cache = {}  # location -> carbon_intensity
            hvac_zone_cache = {}  # hvac_zone -> temperature_c

            try:
                stub = _get_signals_stub()

                for node in valid_candidates:
                    # Query carbon intensity for this node's location (with caching)
                    if node.location not in location_cache:
                        try:
                            ci = stub.GetCarbonIntensity(LocationRequest(location=node.location))
                            location_cache[node.location] = ci.grams_co2_per_kwh
                            logging.debug(
                                f"Carbon intensity for {node.location}: {ci.grams_co2_per_kwh} gCO2/kWh"
                            )
                        except Exception as e:
                            logging.warning(f"Failed to fetch carbon intensity for {node.location}: {e}")
                            location_cache[node.location] = None

                    # Query thermal data for this node's HVAC zone (with caching)
                    if node.hvac_zone not in hvac_zone_cache:
                        try:
                            th = stub.GetThermalData(ZoneRequest(zone=node.hvac_zone))
                            hvac_zone_cache[node.hvac_zone] = th.temperature_c
                            logging.debug(
                                f"Thermal data for {node.hvac_zone}: {th.temperature_c}°C, "
                                f"{th.humidity_percent}% humidity"
                            )
                        except Exception as e:
                            logging.warning(f"Failed to fetch thermal data for {node.hvac_zone}: {e}")
                            hvac_zone_cache[node.hvac_zone] = None

                    # Map this node to its sustainability data
                    node_carbon_map[node.node_id] = location_cache[node.location]
                    node_thermal_map[node.node_id] = hvac_zone_cache[node.hvac_zone]

                # Update Prometheus gauges with first valid node's data (for backward compatibility)
                if valid_candidates:
                    first_node = valid_candidates[0]
                    if node_carbon_map.get(first_node.node_id):
                        GAUGE_CARBON.set(node_carbon_map[first_node.node_id])
                    if node_thermal_map.get(first_node.node_id):
                        GAUGE_TEMP.set(node_thermal_map[first_node.node_id])

                logging.info(
                    f"Fetched sustainability signals for {len(location_cache)} locations "
                    f"and {len(hvac_zone_cache)} HVAC zones"
                )

            except Exception as e:
                logging.warning(f"Failed to fetch sustainability signals: {e}")
                # Continue with empty maps - cost functions will use fallback values

            # Select optimal node using cost function with per-node sustainability data
            optimal = select_optimal_node(
                valid_candidates,
                workload,
                self.cost_weights,
                node_thermal_data=node_thermal_map,
                node_carbon_intensity=node_carbon_map,
            )

            if not optimal:
                logging.error("select_optimal_node returned None despite valid candidates")
                RPC_ERRORS.labels("GetOptimalNode").inc()
                context.set_code(grpc.StatusCode.INTERNAL)
                context.set_details("Internal error in node selection")
                return pb2.NodePlacementResponse()

            # Build response with reason including sustainability data
            node_carbon = node_carbon_map.get(optimal.node_id)
            node_temp = node_thermal_map.get(optimal.node_id)
            reason = self._build_placement_reason(
                optimal,
                workload,
                len(valid_candidates),
                node_carbon,
                node_temp,
            )

            logging.info(f"Selected node: {optimal.node_id} ({reason})")
            
            # Notify consolidation engine of placement (optional integration)
            if self.consolidation_integration_enabled:
                self._notify_consolidation_engine(
                    optimal.node_id,
                    request.pod_name,
                    request.namespace
                )
            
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
        temperature_c: float = None,
    ) -> str:
        """Build human-readable reason for placement decision."""
        parts = [
            f"cost-optimal ({num_candidates} candidates)",
            f"state={node.power_state}",
            f"zone={node.zone}",
            f"location={node.location}",
        ]

        if temperature_c:
            parts.append(f"temp={temperature_c:.1f}°C")

        if carbon_intensity:
            parts.append(f"carbon={carbon_intensity:.1f}gCO2/kWh")

        return ", ".join(parts)
    
    def _notify_consolidation_engine(
        self,
        node_name: str,
        pod_name: str,
        namespace: str
    ) -> None:
        """Notify consolidation engine of new pod placement (optional integration).
        
        This helps prevent the consolidation engine from immediately consolidating
        nodes that just received new pods.
        
        Args:
            node_name: Name of the node where pod was placed
            pod_name: Name of the placed pod
            namespace: Kubernetes namespace
        """
        try:
            stub = _get_consolidation_stub()
            if stub is None:
                # Integration not available
                return
            
            # Import consolidation engine proto
            import consolidation_engine_pb2 as ce_pb2
            
            # Send notification with short timeout (non-blocking)
            stub.NotifyPlacement(
                ce_pb2.PlacementNotification(
                    node_name=node_name,
                    pod_name=pod_name,
                    namespace=namespace
                ),
                timeout=2.0  # Short timeout - don't block placement
            )
            
            CONSOLIDATION_NOTIFICATIONS.labels(status="success").inc()
            CONSOLIDATION_INTEGRATION_HEALTH.set(1)
            logging.debug(
                f"Notified consolidation engine of placement: "
                f"{namespace}/{pod_name} on {node_name}"
            )
            
        except Exception as e:
            # Log but don't fail - notification is optional
            CONSOLIDATION_NOTIFICATIONS.labels(status="failed").inc()
            CONSOLIDATION_INTEGRATION_HEALTH.set(0)
            logging.debug(
                f"Failed to notify consolidation engine (non-critical): {e}"
            )


def serve():
    logging.basicConfig(level=logging.INFO)
    _start_metrics_server()
    port = int(os.getenv("PORT", "50051"))
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))

    # Add main service
    pb2_grpc.add_DecisionEngineServicer_to_server(DecisionEngineServicer(), server)

    # Add health checking service
    health_servicer = health.HealthServicer()
    health_pb2_grpc.add_HealthServicer_to_server(health_servicer, server)

    # Set service health status
    health_servicer.set("", health_pb2.HealthCheckResponse.SERVING)
    health_servicer.set("DecisionEngine", health_pb2.HealthCheckResponse.SERVING)

    server.add_insecure_port(f"[::]:{port}")
    logging.info("DecisionEngine gRPC server listening on port %d", port)
    logging.info("Health checking service enabled")
    server.start()
    server.wait_for_termination()


if __name__ == "__main__":
    serve()
