import os
from pathlib import Path
from concurrent import futures
import logging
import sys

import grpc


def _compile_proto_if_needed():
    try:
        import decision_engine_pb2  # noqa: F401
        import decision_engine_pb2_grpc  # noqa: F401
    except Exception:
        from grpc_tools import protoc
        protoc.main([
            "",
            "-I.",
            "--python_out=.",
            "--grpc_python_out=.",
            "decision_engine.proto",
        ])


def _compile_signals_proto_if_needed():
    third_party_dir = Path(__file__).parent / "third_party" / "sustainability_signals"
    third_party_dir.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(third_party_dir.resolve()))
    try:
        import signals_pb2  # noqa: F401
        import signals_pb2_grpc  # noqa: F401
    except Exception:
        from grpc_tools import protoc
        protoc.main([
            "",
            f"-I{third_party_dir}",
            f"--python_out={third_party_dir}",
            f"--grpc_python_out={third_party_dir}",
            str(third_party_dir / "signals.proto"),
        ])


_compile_proto_if_needed()
_compile_signals_proto_if_needed()
import decision_engine_pb2 as pb2  # noqa: E402
import decision_engine_pb2_grpc as pb2_grpc  # noqa: E402
from signals_pb2 import LocationRequest, ZoneRequest  # type: ignore # noqa: E402
import signals_pb2_grpc as signals_pb2_grpc  # type: ignore # noqa: E402
from prometheus_client import Counter, Histogram, Gauge, start_http_server
import requests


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
    def GetOptimalNode(self, request, context):  # noqa: N802 (gRPC naming)
        RPC_REQUESTS.labels("GetOptimalNode").inc()
        with RPC_LATENCY.labels("GetOptimalNode").time():
            # Fetch sustainability signals to enrich decision context (dummy choice for now).
            location = os.getenv("DEFAULT_LOCATION", "local")
            zone = os.getenv("DEFAULT_ZONE", "z0")
            try:
                stub = _get_signals_stub()
                ci = stub.GetCarbonIntensity(LocationRequest(location=location))
                th = stub.GetThermalData(ZoneRequest(zone=zone))
                reason = (
                    f"signals: {ci.grams_co2_per_kwh} gCO2/kWh, "
                    f"{th.temperature_c}C@{zone}"
                )
                GAUGE_CARBON.set(ci.grams_co2_per_kwh)
                GAUGE_TEMP.set(th.temperature_c)
            except Exception as e:
                logging.warning("Failed to fetch sustainability signals: %s", e)
                RPC_ERRORS.labels("GetOptimalNode").inc()
                reason = "signals-unavailable"

        # Query cluster CPU/memory from Prometheus (best-effort)
        cpu_q = '1 - avg(rate(node_cpu_seconds_total{mode="idle"}[2m]))'
        mem_q = '1 - (sum(node_memory_MemAvailable_bytes)/sum(node_memory_MemTotal_bytes))'
        cpu = _query_prometheus(cpu_q)
        mem = _query_prometheus(mem_q)
        if cpu is not None:
            GAUGE_CPU.set(cpu)
        if mem is not None:
            GAUGE_MEM.set(mem)

        extra = []
        if cpu is not None:
            extra.append(f"cpu={cpu:.2f}")
        if mem is not None:
            extra.append(f"mem={mem:.2f}")
        if extra:
            reason = reason + " | " + ", ".join(extra)

        # Still return a placeholder node for scaffolding.
        return pb2.NodePlacementResponse(
            node_name="node-1",
            reason=reason,
        )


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
