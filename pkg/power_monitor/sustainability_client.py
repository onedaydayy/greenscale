#!/usr/bin/env python3
"""
Sustainability Signals gRPC client for querying carbon intensity.
Queries the sustainability_signals service for location-based carbon intensity data.
"""

import grpc
import logging
from typing import Optional
import sys
import os

logger = logging.getLogger(__name__)


def _compile_proto_if_needed():
    """Compile proto file if generated Python files don't exist."""
    proto_file = os.path.join(os.path.dirname(__file__), 'signals.proto')
    pb2_file = os.path.join(os.path.dirname(__file__), 'signals_pb2.py')

    if not os.path.exists(pb2_file):
        logger.info("Compiling signals.proto...")
        import grpc_tools.protoc
        grpc_tools.protoc.main([
            'grpc_tools.protoc',
            f'--proto_path={os.path.dirname(__file__)}',
            f'--python_out={os.path.dirname(__file__)}',
            f'--grpc_python_out={os.path.dirname(__file__)}',
            proto_file
        ])
        logger.info("✓ Proto compilation complete")


# Compile proto if needed
try:
    _compile_proto_if_needed()
except Exception as e:
    logger.warning(f"Could not compile proto: {e}")

# Import generated proto files
try:
    import signals_pb2
    import signals_pb2_grpc
except ImportError as e:
    logger.error(f"Failed to import generated proto files: {e}")
    logger.error("Make sure signals.proto is copied to pkg/power_monitor/")
    signals_pb2 = None
    signals_pb2_grpc = None


class SustainabilitySignalsClient:
    """Client for querying sustainability signals service."""

    def __init__(self, service_addr: str):
        """
        Initialize sustainability signals client.

        Args:
            service_addr: Address of sustainability_signals service
                         (e.g., "sustainability-signals.greenscale.svc.cluster.local:50053")
        """
        self.service_addr = service_addr
        self.channel = None
        self.stub = None
        self._connect()

    def _connect(self):
        """Establish gRPC connection."""
        try:
            logger.info(f"Connecting to sustainability_signals at {self.service_addr}")
            self.channel = grpc.insecure_channel(self.service_addr)
            self.stub = signals_pb2_grpc.SustainabilitySignalsStub(self.channel)
            logger.info("✓ Connected to sustainability_signals service")
        except Exception as e:
            logger.error(f"Failed to connect to sustainability_signals: {e}")
            self.stub = None

    def get_carbon_intensity(self, location: str) -> Optional[float]:
        """
        Get carbon intensity for a specific location.

        Args:
            location: Location code (e.g., "US", "GB", "SG")

        Returns:
            Carbon intensity in gCO2/kWh or None if unavailable
        """
        if not self.stub or not signals_pb2:
            logger.warning(f"Cannot query carbon intensity - service not available")
            return None

        try:
            request = signals_pb2.LocationRequest(location=location)
            response = self.stub.GetCarbonIntensity(request, timeout=5)

            carbon_intensity = response.grams_co2_per_kwh
            logger.debug(f"Carbon intensity for {location}: {carbon_intensity} gCO2/kWh (source: {response.source})")
            return carbon_intensity

        except grpc.RpcError as e:
            logger.warning(f"Failed to get carbon intensity for {location}: {e.code()} - {e.details()}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error querying carbon intensity: {e}")
            return None

    def close(self):
        """Close gRPC connection."""
        if self.channel:
            self.channel.close()
            logger.info("Closed sustainability_signals connection")
