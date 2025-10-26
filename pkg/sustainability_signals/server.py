import os
from concurrent import futures
import logging

import grpc
import etcd3
from prometheus_client import Counter, Histogram, start_http_server
import signals_pb2 as pb2
import signals_pb2_grpc as pb2_grpc

from carbon_provider import WattTimeProvider
from thermal_provider import EtcdThermalProvider


class SustainabilitySignalsServicer(pb2_grpc.SustainabilitySignalsServicer):
    """gRPC servicer for sustainability signals.

    Provides:
    - Carbon intensity data (gCO₂/kWh) by location/country
    - Thermal data (temperature, humidity, energy) by HVAC zone
    """

    RPC_REQUESTS = Counter("sustainability_signals_rpc_requests_total", "Total RPC requests", ["method"])
    RPC_LATENCY = Histogram("sustainability_signals_rpc_latency_seconds", "RPC latency in seconds", ["method"])
    RPC_ERRORS = Counter("sustainability_signals_rpc_errors_total", "Total RPC errors", ["method", "error_type"])

    def __init__(self, carbon_provider: WattTimeProvider, thermal_provider: EtcdThermalProvider):
        """Initialize the servicer with data providers.

        Args:
            carbon_provider: Provider for carbon intensity data
            thermal_provider: Provider for thermal/HVAC data
        """
        self.carbon_provider = carbon_provider
        self.thermal_provider = thermal_provider
        logging.info("SustainabilitySignalsServicer initialized with real providers")

    def GetCarbonIntensity(self, request, context):  # noqa: N802
        """Get carbon intensity for a location (country code).

        Args:
            request: LocationRequest with location field
            context: gRPC context

        Returns:
            CarbonIntensityResponse with gCO₂/kWh and source metadata
        """
        self.RPC_REQUESTS.labels("GetCarbonIntensity").inc()
        with self.RPC_LATENCY.labels("GetCarbonIntensity").time():
            logging.info("GetCarbonIntensity for location=%s", request.location)

            try:
                # Get carbon intensity from provider
                data = self.carbon_provider.get_carbon_intensity(request.location)

                # Build source metadata
                source_parts = [data.source]
                if data.is_estimated:
                    source_parts.append("estimated")
                source = ", ".join(source_parts)

                return pb2.CarbonIntensityResponse(
                    grams_co2_per_kwh=data.grams_co2_per_kwh,
                    source=source,
                )

            except ValueError as e:
                # Invalid location format
                self.RPC_ERRORS.labels("GetCarbonIntensity", "invalid_location").inc()
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details(str(e))
                return pb2.CarbonIntensityResponse()

            except Exception as e:
                # Unexpected error
                logging.error(f"Error in GetCarbonIntensity: {e}")
                self.RPC_ERRORS.labels("GetCarbonIntensity", "internal_error").inc()
                context.set_code(grpc.StatusCode.INTERNAL)
                context.set_details(f"Internal error: {str(e)}")
                return pb2.CarbonIntensityResponse()

    def GetThermalData(self, request, context):  # noqa: N802
        """Get thermal data for an HVAC zone.

        Args:
            request: ZoneRequest with zone field
            context: gRPC context

        Returns:
            ThermalDataResponse with temperature, humidity, and source metadata
        """
        self.RPC_REQUESTS.labels("GetThermalData").inc()
        with self.RPC_LATENCY.labels("GetThermalData").time():
            logging.info("GetThermalData for zone=%s", request.zone)

            try:
                # Get thermal data from provider
                data = self.thermal_provider.get_thermal_data(request.zone)

                return pb2.ThermalDataResponse(
                    temperature_c=data.temperature_c,
                    humidity_percent=data.humidity_percent,
                    source=data.source,
                )

            except Exception as e:
                # Unexpected error
                logging.error(f"Error in GetThermalData: {e}")
                self.RPC_ERRORS.labels("GetThermalData", "internal_error").inc()
                context.set_code(grpc.StatusCode.INTERNAL)
                context.set_details(f"Internal error: {str(e)}")
                return pb2.ThermalDataResponse()


def _get_etcd_client():
    """Initialize etcd client from environment variables.

    Returns:
        Connected etcd3 client

    Raises:
        Exception: If connection fails
    """
    etcd_endpoints = os.getenv("ETCD_ENDPOINTS", "etcd.datastore.svc.cluster.local:2379")

    # Parse host and port
    if ":" in etcd_endpoints:
        host, port_str = etcd_endpoints.split(":", 1)
        port = int(port_str)
    else:
        host = etcd_endpoints
        port = 2379

    logging.info(f"Connecting to etcd at {host}:{port}")

    try:
        client = etcd3.client(host=host, port=port)
        # Test connection
        client.get("/_health_check")
        logging.info(f"Successfully connected to etcd at {host}:{port}")
        return client
    except Exception as e:
        logging.error(f"Failed to connect to etcd: {e}")
        raise


def serve():
    """Start the Sustainability Signals gRPC server."""
    logging.basicConfig(level=logging.INFO)

    # Expose Prometheus metrics on METRICS_PORT (default 9000)
    mport = int(os.getenv("METRICS_PORT", "9000"))
    start_http_server(mport)
    logging.info(f"SustainabilitySignals metrics server on :{mport}")

    # Initialize etcd client
    try:
        etcd_client = _get_etcd_client()
    except Exception as e:
        logging.error(f"Cannot start service without etcd connection: {e}")
        logging.error("Please ensure etcd is running and ETCD_ENDPOINTS is configured correctly")
        return

    # Initialize providers
    carbon_provider = WattTimeProvider()
    thermal_provider = EtcdThermalProvider(etcd_client)

    # Start gRPC server
    port = int(os.getenv("PORT", "50053"))
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))

    servicer = SustainabilitySignalsServicer(carbon_provider, thermal_provider)
    pb2_grpc.add_SustainabilitySignalsServicer_to_server(servicer, server)

    server.add_insecure_port(f"[::]:{port}")
    logging.info(f"Sustainability Signals gRPC server listening on port {port}")

    server.start()
    logging.info("Server started successfully, waiting for requests...")
    server.wait_for_termination()


if __name__ == "__main__":
    serve()
