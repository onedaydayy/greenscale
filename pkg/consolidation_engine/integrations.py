"""External service client integrations for Consolidation Engine.

This module provides gRPC and HTTP clients for:
- Sustainability Signals Service (carbon intensity, thermal data)
- Predictive Scaling Engine (ML-based predictions)
- Power Management Service (node power control via HTTP)
"""

import os
import logging
from typing import Optional

import grpc
import requests

import signals_pb2_grpc
from signals_pb2 import LocationRequest, ZoneRequest

from metrics import INTEGRATION_HEALTH


# ============================================================================
# SUSTAINABILITY SIGNALS SERVICE (gRPC)
# ============================================================================

def get_signals_stub():
    """Get gRPC stub for Sustainability Signals Service.

    Returns:
        SustainabilitySignalsStub for making gRPC calls
    """
    addr = os.getenv(
        "SUSTAINABILITY_SIGNALS_ADDR",
        "sustainability-signals.greenscale.svc.cluster.local:50053",
    )
    channel = grpc.insecure_channel(addr)
    return signals_pb2_grpc.SustainabilitySignalsStub(channel)


# ============================================================================
# PREDICTIVE SCALING ENGINE (gRPC)
# ============================================================================

def get_predictive_stub():
    """Get gRPC stub for Predictive Scaling Engine.

    Returns:
        PredictiveServiceStub if available, None if proto not compiled
    """
    addr = os.getenv(
        "PREDICTIVE_ENGINE_ADDR",
        "predictive-scaling-engine.greenscale.svc.cluster.local:50054",
    )
    channel = grpc.insecure_channel(addr)

    try:
        import predictive_scaling_pb2_grpc
        return predictive_scaling_pb2_grpc.PredictiveServiceStub(channel)
    except ImportError:
        logging.warning("Predictive engine proto not available")
        return None


# ============================================================================
# POWER MANAGEMENT SERVICE (HTTP REST API)
# ============================================================================

def get_power_management_base_url() -> str:
    """Get base URL for Power Management Service.

    Returns:
        Base URL string (e.g., 'http://power-management-service.greenscale.svc.cluster.local:8000')
    """
    return os.getenv(
        "POWER_MANAGEMENT_SERVICE_URL",
        "http://power-management-service.greenscale.svc.cluster.local:8000"
    )


def check_power_management_health() -> bool:
    """Check if Power Management Service is healthy and reachable.

    Returns:
        True if service is healthy, False otherwise

    Updates:
        INTEGRATION_HEALTH metric for 'power_management' service
    """
    try:
        base_url = get_power_management_base_url()
        response = requests.get(f"{base_url}/health", timeout=5)
        response.raise_for_status()

        health = response.json()
        is_healthy = (
            health.get("status") == "healthy" and
            health.get("etcd") == "connected"
        )

        if is_healthy:
            logging.debug(f"Power Management Service healthy (etcd: {health.get('etcd')})")
            INTEGRATION_HEALTH.labels(service="power_management").set(1)
            return True
        else:
            logging.warning(f"Power Management Service unhealthy: {health}")
            INTEGRATION_HEALTH.labels(service="power_management").set(0)
            return False

    except requests.exceptions.RequestException as e:
        logging.warning(f"Failed to reach Power Management Service: {e}")
        INTEGRATION_HEALTH.labels(service="power_management").set(0)
        return False


def check_all_integrations() -> dict:
    """Check health of all external integrations.

    Returns:
        Dictionary with service names as keys and health status as values
        Example: {'signals': True, 'prometheus': True, 'power_management': False, 'predictive_engine': True}
    """
    health_status = {}

    # Check Sustainability Signals
    try:
        stub = get_signals_stub()
        # Try a lightweight health check (query for a default location)
        location = os.getenv("DEFAULT_LOCATION", "local")
        stub.GetCarbonIntensity(LocationRequest(location=location), timeout=5)
        health_status['signals'] = True
        INTEGRATION_HEALTH.labels(service="signals").set(1)
    except Exception as e:
        logging.warning(f"Sustainability Signals Service unhealthy: {e}")
        health_status['signals'] = False
        INTEGRATION_HEALTH.labels(service="signals").set(0)

    # Check Power Management Service
    health_status['power_management'] = check_power_management_health()

    # Check Predictive Engine (optional)
    try:
        pred_stub = get_predictive_stub()
        if pred_stub:
            health_status['predictive_engine'] = True
            INTEGRATION_HEALTH.labels(service="predictive_engine").set(1)
        else:
            health_status['predictive_engine'] = False
            INTEGRATION_HEALTH.labels(service="predictive_engine").set(0)
    except Exception as e:
        logging.debug(f"Predictive Engine unavailable: {e}")
        health_status['predictive_engine'] = False
        INTEGRATION_HEALTH.labels(service="predictive_engine").set(0)

    # Note: Prometheus health is tracked separately via query functions in metrics.py

    return health_status
