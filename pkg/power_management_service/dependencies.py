"""Dependency injection functions for FastAPI."""
from typing import Annotated
from fastapi import Request, Depends
from prometheus_client import Gauge

from services import NodeService

# Prometheus metrics
PMS_NODES_TOTAL = Gauge("pms_nodes_total", "Total registered nodes")
PMS_NODES_RUNNING = Gauge("pms_nodes_running", "Number of nodes in running state")
PMS_NODES_STOPPED = Gauge("pms_nodes_stopped", "Number of nodes in stopped state")


def get_node_service(request: Request) -> NodeService:
    """Dependency to get NodeService from application state.

    Args:
        request: FastAPI Request object

    Returns:
        NodeService instance from app.state
    """
    return request.app.state.node_service


def update_prometheus_metrics(service: Annotated[NodeService, Depends(get_node_service)]):
    """Dependency to update Prometheus metrics.

    Args:
        service: NodeService instance
    """
    try:
        stats = service.get_node_stats()
        PMS_NODES_TOTAL.set(stats["total"])
        PMS_NODES_RUNNING.set(stats["running"])
        PMS_NODES_STOPPED.set(stats["stopped"])
    except Exception as e:
        print(f"[Dependencies] Error updating Prometheus metrics: {e}")


# Type alias for cleaner annotations
NodeServiceDep = Annotated[NodeService, Depends(get_node_service)]
