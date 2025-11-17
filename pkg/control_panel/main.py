"""GreenScale Control Panel - Dashboard and Introspection Service."""
import os
import logging
from contextlib import asynccontextmanager
from typing import List
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse
from kubernetes import client, config

from models import (
    NodeStatusResponse,
    DecisionLogEntry,
    ConsolidationEvent,
    StressTestRequest,
    HealthResponse,
    PodInfo,
    NodeWithPods,
    CustomerWorkloadRequest,
    CustomerWorkloadResponse,
    StressJobInfo,
)
from k8s_client import KubernetesClient
from log_parser import LogParser

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager.

    Designed to run on host machine (not in cluster).
    Prioritizes local kubeconfig for demo/introspection use.
    """
    logger.info("[Control Panel] Starting service (standalone mode)")

    # Initialize Kubernetes client - prefer local kubeconfig (host machine)
    try:
        # Try local kubeconfig first (for host machine deployment)
        kubeconfig_path = os.getenv("KUBECONFIG", None)
        try:
            if kubeconfig_path:
                config.load_kube_config(config_file=kubeconfig_path)
                logger.info(f"[Control Panel] Loaded kubeconfig from {kubeconfig_path}")
            else:
                config.load_kube_config()
                logger.info("[Control Panel] Loaded default kubeconfig (~/.kube/config)")
        except Exception as e:
            # Fallback to in-cluster config (if running in k8s for some reason)
            logger.warning(f"[Control Panel] Local kubeconfig not found: {e}")
            config.load_incluster_config()
            logger.info("[Control Panel] Loaded in-cluster k8s config (fallback)")

        app.state.k8s_client = KubernetesClient()
        app.state.log_parser = LogParser(app.state.k8s_client)
        logger.info("[Control Panel] Initialized successfully")

    except Exception as e:
        logger.error(f"[Control Panel] Failed to initialize: {e}")
        # Create clients anyway for graceful degradation
        app.state.k8s_client = KubernetesClient()
        app.state.log_parser = LogParser(app.state.k8s_client)

    yield  # Application is running

    logger.info("[Control Panel] Shutting down")


# Create FastAPI app
app = FastAPI(
    title="GreenScale Control Panel",
    description="Dashboard and introspection tool for GreenScale cluster",
    version="1.0.0",
    lifespan=lifespan,
)

# Mount static files
static_dir = os.path.join(os.path.dirname(__file__), "static")
if os.path.exists(static_dir):
    app.mount("/static", StaticFiles(directory=static_dir), name="static")


# ============================================================================
# ROUTES
# ============================================================================


@app.get("/", response_class=HTMLResponse, tags=["Frontend"])
async def index():
    """Serve the main dashboard HTML."""
    html_file = os.path.join(os.path.dirname(__file__), "static", "index.html")
    if os.path.exists(html_file):
        return FileResponse(html_file)
    else:
        return HTMLResponse(
            content="<h1>GreenScale Control Panel</h1><p>index.html not found</p>",
            status_code=200,
        )


@app.get("/health", response_model=HealthResponse, tags=["System"])
async def health_check():
    """Health check endpoint."""
    try:
        k8s_client: KubernetesClient = app.state.k8s_client
        # Test k8s connectivity by listing nodes
        k8s_client.list_nodes()
        return HealthResponse(status="healthy", kubernetes="connected")
    except Exception as e:
        return HealthResponse(
            status="degraded",
            kubernetes="disconnected",
            error=str(e),
        )


@app.get("/api/nodes", response_model=List[NodeStatusResponse], tags=["API"])
async def get_nodes():
    """Get status of all cluster nodes.

    Returns:
        List of node status objects with CPU, memory, and pod counts
    """
    try:
        k8s_client: KubernetesClient = app.state.k8s_client
        nodes = k8s_client.get_node_status()
        return nodes

    except Exception as e:
        logger.error(f"[Control Panel] Failed to get nodes: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to get nodes: {str(e)}")


@app.get("/api/decisions", response_model=List[DecisionLogEntry], tags=["API"])
async def get_decisions(limit: int = 20):
    """Parse decision engine logs and return recent placement decisions.

    Args:
        limit: Maximum number of decisions to return (default: 20)

    Returns:
        List of decision log entries
    """
    try:
        log_parser: LogParser = app.state.log_parser
        decisions = log_parser.parse_decision_logs(limit=limit)
        return decisions

    except Exception as e:
        logger.error(f"[Control Panel] Failed to parse decision logs: {e}")
        raise HTTPException(
            status_code=500, detail=f"Failed to parse decision logs: {str(e)}"
        )


@app.get("/api/consolidations", response_model=List[ConsolidationEvent], tags=["API"])
async def get_consolidations(limit: int = 10):
    """Parse consolidation engine logs and return recent events.

    Args:
        limit: Maximum number of events to return (default: 10)

    Returns:
        List of consolidation events
    """
    try:
        log_parser: LogParser = app.state.log_parser
        events = log_parser.parse_consolidation_logs(limit=limit)
        return events

    except Exception as e:
        logger.error(f"[Control Panel] Failed to parse consolidation logs: {e}")
        raise HTTPException(
            status_code=500, detail=f"Failed to parse consolidation logs: {str(e)}"
        )


@app.post("/api/consolidation/trigger", tags=["API"])
async def trigger_consolidation():
    """Manually trigger consolidation analysis via gRPC.

    This immediately runs consolidation analysis, bypassing the periodic timer.
    The consolidation engine will:
    1. Analyze current cluster utilization
    2. Detect underutilized nodes
    3. Migrate pods if necessary
    4. Power down idle nodes

    Returns:
        Consolidation result from the engine
    """
    import grpc

    try:
        # Import proto files from consolidation_engine directory
        import sys
        import os

        # Add consolidation_engine directory to path to import generated proto files
        proto_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "consolidation_engine"))
        if proto_dir not in sys.path:
            sys.path.insert(0, proto_dir)

        try:
            import consolidation_engine_pb2 as ce_pb2
            import consolidation_engine_pb2_grpc as ce_pb2_grpc
        except ImportError as ie:
            logger.error(f"[Control Panel] Failed to import proto files: {ie}")
            logger.error(f"[Control Panel] Proto directory: {proto_dir}")
            raise HTTPException(
                status_code=500,
                detail="Consolidation engine proto files not found. Run proto compilation first."
            )

        # Connect to consolidation engine
        # Try to detect if we're in-cluster or on host
        in_cluster = os.path.exists('/var/run/secrets/kubernetes.io/serviceaccount')

        if in_cluster:
            # Running inside k8s cluster - use service DNS
            consolidation_addr = os.getenv(
                "CONSOLIDATION_ENGINE_ADDR",
                "consolidation-engine.greenscale.svc.cluster.local:50052"
            )
        else:
            # Running on host - use localhost (requires port-forward)
            consolidation_addr = os.getenv(
                "CONSOLIDATION_ENGINE_ADDR",
                "localhost:50052"
            )

        logger.info(f"[Control Panel] Connecting to consolidation engine at {consolidation_addr}")

        channel = grpc.insecure_channel(consolidation_addr)
        stub = ce_pb2_grpc.ConsolidationEngineStub(channel)

        try:
            # Trigger consolidation (dry_run=False to actually execute)
            request = ce_pb2.ConsolidationRequest(dry_run=False)
            response = stub.TriggerConsolidation(request, timeout=30)

            return {
                "success": response.success,
                "message": response.message,
                "affected_nodes": list(response.affected_nodes) if response.affected_nodes else [],
            }

        except grpc.RpcError as rpc_err:
            if not in_cluster and "Connection refused" in str(rpc_err):
                # Provide helpful error message for missing port-forward
                raise HTTPException(
                    status_code=503,
                    detail=(
                        f"Failed to connect to consolidation engine at {consolidation_addr}. "
                        f"Port-forward required: kubectl --kubeconfig k3s-kubeconfig.yaml "
                        f"-n greenscale port-forward svc/consolidation-engine 50052:50052"
                    )
                )
            raise
        finally:
            channel.close()

    except grpc.RpcError as e:
        logger.error(f"[Control Panel] gRPC error triggering consolidation: {e}")
        raise HTTPException(
            status_code=503,
            detail=f"Failed to communicate with consolidation engine: {e.details()}"
        )
    except Exception as e:
        logger.error(f"[Control Panel] Failed to trigger consolidation: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Failed to trigger consolidation: {str(e)}"
        )


@app.post("/api/stress/start", tags=["API"])
async def start_stress_test(request: StressTestRequest):
    """Start a stress test via workload_simulator.

    This is a proxy endpoint that forwards the request to the workload_simulator service.

    NOTE: When running on host, you need to port-forward the workload-simulator service:
    kubectl --kubeconfig k3s-kubeconfig.yaml -n default port-forward svc/workload-simulator 8100:8100

    Args:
        request: Stress test configuration

    Returns:
        Response from workload_simulator
    """
    import httpx

    # Default to localhost (assumes port-forward when running on host)
    workload_sim_url = os.getenv(
        "WORKLOAD_SIMULATOR_URL",
        "http://localhost:8100",
    )

    try:
        async with httpx.AsyncClient() as http_client:
            response = await http_client.post(
                f"{workload_sim_url}/stress/start",
                json=request.dict(),
                timeout=10.0,
            )
            response.raise_for_status()
            return response.json()

    except httpx.HTTPStatusError as e:
        logger.error(f"[Control Panel] Stress test failed: {e.response.text}")
        raise HTTPException(
            status_code=e.response.status_code,
            detail=f"Stress test failed: {e.response.text}",
        )
    except Exception as e:
        logger.error(f"[Control Panel] Failed to start stress test: {e}")
        raise HTTPException(
            status_code=500, detail=f"Failed to start stress test: {str(e)}"
        )


@app.post("/api/stress/stop/{job_id}", tags=["API"])
async def stop_stress_test(job_id: str):
    """Stop a running stress test via workload_simulator.

    Args:
        job_id: Job identifier

    Returns:
        Response from workload_simulator
    """
    import httpx

    workload_sim_url = os.getenv(
        "WORKLOAD_SIMULATOR_URL",
        "http://localhost:8100",
    )

    try:
        async with httpx.AsyncClient() as http_client:
            response = await http_client.post(
                f"{workload_sim_url}/stress/stop/{job_id}",
                timeout=10.0,
            )
            response.raise_for_status()
            return response.json()

    except httpx.HTTPStatusError as e:
        logger.error(f"[Control Panel] Failed to stop stress test: {e.response.text}")
        raise HTTPException(
            status_code=e.response.status_code,
            detail=f"Failed to stop stress test: {e.response.text}",
        )
    except Exception as e:
        logger.error(f"[Control Panel] Failed to stop stress test: {e}")
        raise HTTPException(
            status_code=500, detail=f"Failed to stop stress test: {str(e)}"
        )


@app.get("/api/stress/list", response_model=List[StressJobInfo], tags=["API"])
async def list_stress_tests():
    """List all stress test jobs via workload_simulator.

    Returns:
        List of stress job information
    """
    import httpx

    workload_sim_url = os.getenv(
        "WORKLOAD_SIMULATOR_URL",
        "http://localhost:8100",
    )

    try:
        async with httpx.AsyncClient() as http_client:
            response = await http_client.get(
                f"{workload_sim_url}/stress/list",
                timeout=10.0,
            )
            response.raise_for_status()
            return response.json()

    except httpx.HTTPStatusError as e:
        logger.error(f"[Control Panel] Failed to list stress tests: {e.response.text}")
        raise HTTPException(
            status_code=e.response.status_code,
            detail=f"Failed to list stress tests: {e.response.text}",
        )
    except Exception as e:
        logger.error(f"[Control Panel] Failed to list stress tests: {e}")
        raise HTTPException(
            status_code=500, detail=f"Failed to list stress tests: {str(e)}"
        )


@app.get("/api/pods", response_model=List[PodInfo], tags=["API"])
async def get_pods():
    """Get all pods with node mappings.

    Returns:
        List of pod information
    """
    try:
        k8s_client: KubernetesClient = app.state.k8s_client
        pods = k8s_client.list_all_pods()
        return pods

    except Exception as e:
        logger.error(f"[Control Panel] Failed to get pods: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to get pods: {str(e)}")


@app.get("/api/customer/workloads", response_model=List[PodInfo], tags=["API"])
async def list_customer_workloads():
    """List customer workload pods.

    Returns:
        List of customer workload pods
    """
    try:
        k8s_client: KubernetesClient = app.state.k8s_client
        workloads = k8s_client.list_customer_workloads()
        return workloads

    except Exception as e:
        logger.error(f"[Control Panel] Failed to list customer workloads: {e}")
        raise HTTPException(
            status_code=500, detail=f"Failed to list customer workloads: {str(e)}"
        )


@app.post("/api/customer/deploy", response_model=CustomerWorkloadResponse, tags=["API"])
async def deploy_customer_workload(request: CustomerWorkloadRequest):
    """Deploy a new customer workload pod.

    Args:
        request: Customer workload configuration

    Returns:
        Deployment response
    """
    try:
        k8s_client: KubernetesClient = app.state.k8s_client
        result = k8s_client.deploy_customer_workload(
            workload_name=request.workload_name,
            target_node=request.target_node,
            cpu_request=request.cpu_request,
            memory_request=request.memory_request,
        )
        return CustomerWorkloadResponse(**result)

    except Exception as e:
        logger.error(f"[Control Panel] Failed to deploy customer workload: {e}")
        raise HTTPException(
            status_code=500, detail=f"Failed to deploy customer workload: {str(e)}"
        )


@app.delete("/api/customer/{pod_name}", tags=["API"])
async def delete_customer_workload(pod_name: str):
    """Delete a customer workload pod.

    Args:
        pod_name: Pod name to delete

    Returns:
        Success message
    """
    try:
        k8s_client: KubernetesClient = app.state.k8s_client
        success = k8s_client.delete_customer_workload(pod_name)

        if not success:
            raise HTTPException(status_code=404, detail=f"Pod {pod_name} not found")

        return {"status": "success", "message": f"Pod {pod_name} deleted successfully"}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[Control Panel] Failed to delete customer workload: {e}")
        raise HTTPException(
            status_code=500, detail=f"Failed to delete customer workload: {str(e)}"
        )


@app.post("/api/nodes/{node_name}/untaint", tags=["API"])
async def untaint_node(node_name: str):
    """Remove consolidation cooldown taint from a node.

    Args:
        node_name: Node name to untaint

    Returns:
        Success message
    """
    try:
        import subprocess

        # Use kubectl directly (simpler and more reliable)
        kubeconfig = os.getenv("KUBECONFIG", "k3s-kubeconfig.yaml")
        result = subprocess.run(
            [
                "kubectl", "--kubeconfig", kubeconfig,
                "taint", "node", node_name,
                "greenscale.io/consolidation-cooldown:NoSchedule-"
            ],
            capture_output=True,
            text=True,
            timeout=10
        )

        if result.returncode == 0:
            logger.info(f"[Control Panel] Removed cooldown taint from {node_name}")
            return {"status": "success", "message": f"Removed cooldown taint from {node_name}"}
        elif "not found" in result.stderr.lower():
            return {"status": "success", "message": f"Node {node_name} has no cooldown taint"}
        else:
            raise Exception(f"kubectl taint failed: {result.stderr}")

    except Exception as e:
        logger.error(f"[Control Panel] Failed to untaint node {node_name}: {e}")
        raise HTTPException(
            status_code=500, detail=f"Failed to untaint node: {str(e)}"
        )


@app.post("/api/nodes/{node_name}/power-off", tags=["API"])
async def power_off_node(node_name: str):
    """Force power off a node via Power Management Service.

    Args:
        node_name: Node name to power off

    Returns:
        Success message
    """
    try:
        import httpx

        # Call Power Management Service
        # Default to localhost:8080 since control panel runs on host
        pms_url = os.getenv("POWER_MANAGEMENT_SERVICE_URL", "http://localhost:8080")

        async with httpx.AsyncClient(timeout=30.0) as http_client:
            response = await http_client.post(f"{pms_url}/nodes/{node_name}/power-off")
            response.raise_for_status()
            result = response.json()

            logger.info(f"[Control Panel] Powered off node {node_name} via PMS")
            return {
                "status": "success",
                "message": f"Node {node_name} powered off",
                "pms_response": result
            }

    except httpx.HTTPError as e:
        logger.error(f"[Control Panel] Failed to power off node {node_name}: {e}")
        raise HTTPException(
            status_code=500, detail=f"Failed to power off node via PMS: {str(e)}"
        )
    except Exception as e:
        logger.error(f"[Control Panel] Failed to power off node {node_name}: {e}")
        raise HTTPException(
            status_code=500, detail=f"Failed to power off node: {str(e)}"
        )


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8200"))
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=port,
        reload=False,
        log_level="info",
    )
