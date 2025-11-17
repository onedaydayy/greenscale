"""GreenScale Power Management Service - FastAPI Application."""
from contextlib import asynccontextmanager
from typing import List
import asyncio
import logging
import etcd3
from fastapi import FastAPI, Response, HTTPException, Depends
from prometheus_client import Counter, generate_latest, CONTENT_TYPE_LATEST

from config import settings
from models import (
    NodeInfo,
    NodeRegistration,
    PowerActionResponse,
    HealthResponse,
)
from services import NodeService
from dependencies import NodeServiceDep, update_prometheus_metrics
from sync import sync_vm_states

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger(__name__)


# Prometheus metrics
PMS_ACTIONS = Counter(
    "pms_actions_total", "Power actions executed", ["action", "status"]
)


async def periodic_sync_task(app: FastAPI):
    """Background task for periodic VM state synchronization.

    Runs every SYNC_INTERVAL_SECONDS (default: 30s) to ensure etcd
    power states match actual VM states from vmEngine.

    Args:
        app: FastAPI application instance with node_service in state
    """
    sync_interval = settings.SYNC_INTERVAL_SECONDS
    logger.info(f"[PMS] Starting periodic VM state sync task (interval: {sync_interval}s)")

    while True:
        try:
            await asyncio.sleep(sync_interval)

            node_service = app.state.node_service
            logger.debug("[PMS] Running periodic VM state sync")

            # Run sync (blocking operation, but quick enough for async context)
            result = await asyncio.to_thread(sync_vm_states, node_service)

            # Log results if interesting
            if result["mismatches_found"] > 0 or result["nodes_unregistered"] > 0:
                logger.info(f"[PMS] Sync completed: {result}")
            else:
                logger.debug(f"[PMS] Sync completed: {result}")

        except asyncio.CancelledError:
            logger.info("[PMS] Sync task cancelled, shutting down")
            raise
        except Exception as e:
            logger.error(f"[PMS] Error in sync task: {e}", exc_info=True)
            # Continue running despite errors


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager - handles startup and shutdown.

    Startup:
        - Initialize etcd client
        - Create NodeService instance
        - Store in app.state for dependency injection

    Shutdown:
        - Clean up resources (if needed)
    """
    # Startup
    print(f"[PMS] Starting Power Management Service")
    print(f"[PMS] etcd endpoints: {settings.ETCD_ENDPOINTS}")
    print(f"[PMS] Simulated boot time: {settings.SIMULATE_BOOT_TIME}s")
    print(f"[PMS] Simulated shutdown time: {settings.SIMULATE_SHUTDOWN_TIME}s")

    try:
        # Initialize etcd client
        host, port = settings.get_etcd_host_port()
        etcd_client = etcd3.client(host=host, port=port)

        # Test connection
        etcd_client.get("/_health_check")
        print(f"[PMS] Connected to etcd at {host}:{port}")

        # Create NodeService and store in app state
        app.state.node_service = NodeService(etcd_client)
        print("[PMS] NodeService initialized")

    except Exception as e:
        print(f"[PMS] WARNING: Failed to connect to etcd: {e}")
        print("[PMS] Service will start but may not function correctly")
        # Create service anyway for graceful degradation
        host, port = settings.get_etcd_host_port()
        app.state.node_service = NodeService(etcd3.client(host=host, port=port))

    # Start background sync task if enabled
    sync_task = None
    if settings.SYNC_ENABLED:
        logger.info("[PMS] VM state sync is ENABLED")
        sync_task = asyncio.create_task(periodic_sync_task(app))
    else:
        logger.info("[PMS] VM state sync is DISABLED")

    yield  # Application is running

    # Shutdown
    print("[PMS] Shutting down Power Management Service")

    # Cancel background sync task
    if sync_task:
        sync_task.cancel()
        try:
            await sync_task
        except asyncio.CancelledError:
            logger.info("[PMS] Sync task shutdown complete")

    # Clean up resources if needed
    # etcd3 client doesn't require explicit cleanup


# Create FastAPI app with lifespan
app = FastAPI(
    title="GreenScale Power Management Service",
    description="IPMI/BMC abstraction layer for node power control (simulated)",
    version="1.0.0",
    lifespan=lifespan,
)


# ============================================================================
# ROUTES - Thin wrappers around NodeService methods
# ============================================================================


@app.get("/health", response_model=HealthResponse, tags=["System"])
async def health_check(service: NodeServiceDep):
    """Health check endpoint - verifies etcd connectivity."""
    try:
        # Test etcd connection by attempting a simple operation
        service.client.get("/_health_check")
        return HealthResponse(status="healthy", etcd="connected")
    except Exception as e:
        return HealthResponse(
            status="unhealthy", etcd="disconnected", error=str(e)
        )


@app.get("/metrics", tags=["System"])
async def metrics(service: NodeServiceDep):
    """Prometheus metrics endpoint."""
    # Update gauges before returning metrics
    update_prometheus_metrics(service)
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post(
    "/nodes/{node_id}/power-on",
    response_model=PowerActionResponse,
    tags=["Power Control"],
)
async def power_on(node_id: str, service: NodeServiceDep):
    """Power on a node (calls vmEngine if available).

    Args:
        node_id: Unique node identifier
        service: Injected NodeService instance

    Returns:
        PowerActionResponse with action result
    """
    print(f"[PMS] Power ON requested for node: {node_id}")

    try:
        # Use the integrated power_on_node method
        success, message = service.power_on_node(node_id)

        # Get updated node info
        node_info = service.get_node(node_id)
        boot_time = node_info.metadata.hardware.boot_time_seconds if node_info else 30

        PMS_ACTIONS.labels(action="power_on", status="success").inc()

        return PowerActionResponse(
            node_id=node_id,
            action="power-on",
            status="success",
            message=message,
            simulated_delay_seconds=boot_time,
            new_state="running",
        )

    except HTTPException:
        PMS_ACTIONS.labels(action="power_on", status="error").inc()
        raise
    except Exception as e:
        PMS_ACTIONS.labels(action="power_on", status="error").inc()
        raise HTTPException(status_code=500, detail=f"Power-on failed: {str(e)}")


@app.post(
    "/nodes/{node_id}/power-off",
    response_model=PowerActionResponse,
    tags=["Power Control"],
)
async def power_off(node_id: str, service: NodeServiceDep):
    """Power off a node (calls vmEngine if available).

    Args:
        node_id: Unique node identifier
        service: Injected NodeService instance

    Returns:
        PowerActionResponse with action result
    """
    print(f"[PMS] Power OFF requested for node: {node_id}")

    try:
        # Use the integrated power_off_node method
        success, message = service.power_off_node(node_id)

        shutdown_time = settings.SIMULATE_SHUTDOWN_TIME

        PMS_ACTIONS.labels(action="power_off", status="success").inc()

        return PowerActionResponse(
            node_id=node_id,
            action="power-off",
            status="success",
            message=message,
            simulated_delay_seconds=shutdown_time,
            new_state="stopped",
        )

    except HTTPException:
        PMS_ACTIONS.labels(action="power_off", status="error").inc()
        raise
    except Exception as e:
        PMS_ACTIONS.labels(action="power_off", status="error").inc()
        raise HTTPException(status_code=500, detail=f"Power-off failed: {str(e)}")


@app.get("/nodes/{node_id}", response_model=NodeInfo, tags=["Node Management"])
async def get_node(node_id: str, service: NodeServiceDep):
    """Retrieve node metadata and current state.

    Args:
        node_id: Unique node identifier
        service: Injected NodeService instance

    Returns:
        NodeInfo with metadata and state
    """
    node_info = service.get_node(node_id)
    if not node_info:
        raise HTTPException(status_code=404, detail=f"Node {node_id} not found")
    return node_info


@app.get("/nodes", response_model=List[NodeInfo], tags=["Node Management"])
async def list_nodes(service: NodeServiceDep):
    """List all registered nodes with their metadata and state.

    Args:
        service: Injected NodeService instance

    Returns:
        List of NodeInfo objects
    """
    node_ids = service.list_nodes()
    nodes = []

    for node_id in node_ids:
        node_info = service.get_node(node_id)
        if node_info:
            nodes.append(node_info)

    return nodes


@app.post(
    "/nodes",
    response_model=NodeInfo,
    status_code=201,
    tags=["Node Management"],
)
async def register_node(
    registration: NodeRegistration,
    service: NodeServiceDep,
):
    """Register a new node with metadata.

    Args:
        registration: Node registration data
        service: Injected NodeService instance

    Returns:
        NodeInfo for the newly registered node
    """
    node_info = service.register_node(registration)

    # Update metrics after registration
    update_prometheus_metrics(service)

    return node_info


@app.delete("/nodes/{node_id}", tags=["Node Management"])
async def unregister_node(node_id: str, service: NodeServiceDep):
    """Unregister a node and delete all its data.

    Args:
        node_id: Unique node identifier
        service: Injected NodeService instance

    Returns:
        Success message
    """
    service.delete_node(node_id)

    # Update metrics after deletion
    update_prometheus_metrics(service)

    return {"message": f"Node {node_id} unregistered successfully"}


# ============================================================================
# MAIN - For local development with `uvicorn main:app` or `fastapi dev main.py`
# ============================================================================

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=settings.PORT,
        reload=False,
        log_level="info",
    )
