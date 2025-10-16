import os
from concurrent import futures
import logging

import grpc
from prometheus_client import Counter, Histogram, start_http_server


def _compile_proto_if_needed():
    try:
        import signals_pb2  # noqa: F401
        import signals_pb2_grpc  # noqa: F401
    except Exception:
        from grpc_tools import protoc
        protoc.main([
            "",
            "-I.",
            "--python_out=.",
            "--grpc_python_out=.",
            "signals.proto",
        ])


_compile_proto_if_needed()
import signals_pb2 as pb2  # noqa: E402
import signals_pb2_grpc as pb2_grpc  # noqa: E402


class SustainabilitySignalsServicer(pb2_grpc.SustainabilitySignalsServicer):
    RPC_REQUESTS = Counter("sustainability_signals_rpc_requests_total", "Total RPC requests", ["method"]) 
    RPC_LATENCY = Histogram("sustainability_signals_rpc_latency_seconds", "RPC latency in seconds", ["method"]) 

    def GetCarbonIntensity(self, request, context):  # noqa: N802
        self.RPC_REQUESTS.labels("GetCarbonIntensity").inc()
        with self.RPC_LATENCY.labels("GetCarbonIntensity").time():
            logging.info("GetCarbonIntensity for location=%s", request.location)
            return pb2.CarbonIntensityResponse(
                grams_co2_per_kwh=123.45,
                source="dummy-provider",
            )

    def GetThermalData(self, request, context):  # noqa: N802
        self.RPC_REQUESTS.labels("GetThermalData").inc()
        with self.RPC_LATENCY.labels("GetThermalData").time():
            logging.info("GetThermalData for zone=%s", request.zone)
            return pb2.ThermalDataResponse(
                temperature_c=24.2,
                humidity_percent=45.0,
                source="mock-hvac",
            )


def serve():
    logging.basicConfig(level=logging.INFO)
    # Expose metrics on METRICS_PORT (default 9000)
    mport = int(os.getenv("METRICS_PORT", "9000"))
    start_http_server(mport)
    logging.info("SustainabilitySignals metrics server on :%d", mport)
    port = int(os.getenv("PORT", "50051"))
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    pb2_grpc.add_SustainabilitySignalsServicer_to_server(SustainabilitySignalsServicer(), server)
    server.add_insecure_port(f"[::]:{port}")
    logging.info("Sustainability Signals gRPC server listening on port %d", port)
    server.start()
    server.wait_for_termination()


if __name__ == "__main__":
    serve()
