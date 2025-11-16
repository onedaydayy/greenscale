"""GreenScale Workload Simulator - FastAPI Application.

This service generates controllable CPU/memory stress to demonstrate
consolidation and energy-aware scheduling in the GreenScale cluster.
"""
import os
import logging
from contextlib import asynccontextmanager
from typing import List
from fastapi import FastAPI, HTTPException, Response
from prometheus_client import Counter, Gauge, generate_latest, CONTENT_TYPE_LATEST, REGISTRY

from models import StressRequest, StressResponse, JobStatusResponse, HealthResponse
from k8s_manager import KubernetesJobManager

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)

# Prometheus metrics (with duplicate protection)
try:
    STRESS_JOBS_TOTAL = Counter(
        "workload_simulator_jobs_total",
        "Total stress test jobs created",
        ["intensity", "status"],
    )
except ValueError:
    # Metric already registered (module reimported)
    STRESS_JOBS_TOTAL = REGISTRY._names_to_collectors["workload_simulator_jobs_total"]

try:
    ACTIVE_STRESS_JOBS = Gauge(
        "workload_simulator_active_jobs", "Currently active stress test jobs"
    )
except ValueError:
    # Metric already registered (module reimported)
    ACTIVE_STRESS_JOBS = REGISTRY._names_to_collectors["workload_simulator_active_jobs"]


def get_k8s_manager(app: FastAPI) -> KubernetesJobManager:
    """Get or create Kubernetes manager (helper for testing compatibility)."""
    if not hasattr(app.state, 'k8s_manager') or app.state.k8s_manager is None:
        logger.warning("[Workload Simulator] K8s manager not initialized, creating new instance")
        app.state.k8s_manager = KubernetesJobManager()
    return app.state.k8s_manager


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    logger.info("[Workload Simulator] Starting service")

    # Initialize Kubernetes manager
    try:
        app.state.k8s_manager = KubernetesJobManager()
        logger.info("[Workload Simulator] Kubernetes manager initialized")
    except Exception as e:
        logger.error(f"[Workload Simulator] Failed to initialize k8s manager: {e}")
        # Create manager anyway for graceful degradation
        app.state.k8s_manager = KubernetesJobManager()

    yield  # Application is running

    logger.info("[Workload Simulator] Shutting down")


# Create FastAPI app
app = FastAPI(
    title="GreenScale Workload Simulator",
    description="Controllable CPU/memory stress testing for consolidation demonstration",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health", response_model=HealthResponse, tags=["System"])
async def health_check():
    """Health check endpoint."""
    try:
        # Test k8s connectivity
        k8s_manager = get_k8s_manager(app)
        k8s_manager.list_jobs()
        return HealthResponse(status="healthy", kubernetes="connected")
    except Exception as e:
        return HealthResponse(
            status="degraded",
            kubernetes="disconnected",
            error=str(e),
        )


@app.get("/metrics", tags=["System"])
async def metrics():
    """Prometheus metrics endpoint."""
    # Update active jobs gauge
    try:
        k8s_manager = get_k8s_manager(app)
        jobs = k8s_manager.list_jobs()
        active_count = sum(1 for job in jobs if job["status"] == "running")
        ACTIVE_STRESS_JOBS.set(active_count)
    except Exception:
        pass

    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/stress/start", response_model=StressResponse, tags=["Stress Testing"])
async def start_stress_test(request: StressRequest):
    """Start a stress test on a target node.

    Args:
        request: Stress test configuration (intensity, duration, target_node)

    Returns:
        StressResponse with job_id and status
    """
    logger.info(
        f"[Workload Simulator] Starting stress test: "
        f"intensity={request.intensity}, node={request.target_node}, "
        f"duration={request.duration_seconds}s"
    )

    try:
        k8s_manager = get_k8s_manager(app)
        job_id = k8s_manager.create_stress_job(
            intensity=request.intensity,
            duration_seconds=request.duration_seconds,
            target_node=request.target_node,
        )

        STRESS_JOBS_TOTAL.labels(
            intensity=request.intensity,
            status="created",
        ).inc()

        return StressResponse(
            job_id=job_id,
            status="running",
            message=f"Stress test started on node {request.target_node}",
            intensity=request.intensity,
            target_node=request.target_node,
            duration_seconds=request.duration_seconds,
        )

    except Exception as e:
        logger.error(f"[Workload Simulator] Failed to create stress job: {e}")
        STRESS_JOBS_TOTAL.labels(
            intensity=request.intensity,
            status="failed",
        ).inc()
        raise HTTPException(status_code=500, detail=f"Failed to create stress job: {str(e)}")


@app.post("/stress/stop/{job_id}", response_model=StressResponse, tags=["Stress Testing"])
async def stop_stress_test(job_id: str):
    """Stop a running stress test.

    Args:
        job_id: Job identifier (e.g., stress-abc123)

    Returns:
        StressResponse with updated status
    """
    logger.info(f"[Workload Simulator] Stopping stress test: {job_id}")

    try:
        k8s_manager = get_k8s_manager(app)
        success = k8s_manager.delete_job(job_id)

        if not success:
            raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

        return StressResponse(
            job_id=job_id,
            status="stopped",
            message=f"Stress test {job_id} stopped",
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[Workload Simulator] Failed to stop stress job {job_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to stop stress job: {str(e)}")


@app.get("/stress/status/{job_id}", response_model=JobStatusResponse, tags=["Stress Testing"])
async def get_stress_status(job_id: str):
    """Get status of a stress test job.

    Args:
        job_id: Job identifier

    Returns:
        JobStatusResponse with job details
    """
    try:
        k8s_manager = get_k8s_manager(app)
        status = k8s_manager.get_job_status(job_id)

        if not status:
            raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

        return JobStatusResponse(**status)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[Workload Simulator] Failed to get status for {job_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to get job status: {str(e)}")


@app.get("/stress/list", response_model=List[JobStatusResponse], tags=["Stress Testing"])
async def list_stress_tests():
    """List all stress test jobs.

    Returns:
        List of JobStatusResponse objects
    """
    try:
        k8s_manager = get_k8s_manager(app)
        jobs = k8s_manager.list_jobs()
        return [JobStatusResponse(**job) for job in jobs]

    except Exception as e:
        logger.error(f"[Workload Simulator] Failed to list jobs: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to list jobs: {str(e)}")


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8100"))
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=port,
        reload=False,
        log_level="info",
    )
