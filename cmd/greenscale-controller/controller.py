"""GreenScale Kubernetes Controller.

This controller watches Pod creation events and schedules them to optimal nodes
using the decision_engine service.
"""

import logging
import os
import subprocess
import sys
from pathlib import Path

import grpc
import kopf
import requests
from kubernetes import client, config
from prometheus_client import Counter, Gauge, start_http_server


# ============================================================================
# Proto Import (pre-compiled in Docker image)
# ============================================================================

# Import generated modules (compiled at Docker build time)
import decision_engine_pb2 as de_pb2
import decision_engine_pb2_grpc as de_pb2_grpc

# Import consolidation engine proto (optional dependency)
try:
    import consolidation_engine_pb2 as ce_pb2
    import consolidation_engine_pb2_grpc as ce_pb2_grpc
    _CONSOLIDATION_PROTO_AVAILABLE = True
except ImportError:
    _CONSOLIDATION_PROTO_AVAILABLE = False
    logging.warning("Consolidation engine proto not available, consolidation notifications disabled")


# ============================================================================
# Configuration
# ============================================================================

DECISION_ENGINE_ADDR = os.getenv(
    "DECISION_ENGINE_ADDR",
    "decision-engine.greenscale.svc.cluster.local:50051"
)

CONSOLIDATION_ENGINE_ADDR = os.getenv(
    "CONSOLIDATION_ENGINE_ADDR",
    "consolidation-engine.greenscale.svc.cluster.local:50052"
)

POWER_MANAGEMENT_URL = os.getenv(
    "POWER_MANAGEMENT_URL",
    "http://power-management-service.greenscale.svc.cluster.local:8000"
)

# Namespaces to skip (system namespaces)
SKIP_NAMESPACES = {'kube-system', 'kube-public', 'kube-node-lease', 'greenscale', 'monitoring', 'datastore'}

# Global gRPC channel and stub
_decision_stub = None
_consolidation_stub = None
_k8s_api = None

# Prometheus metrics
CONSOLIDATION_NOTIFICATIONS = Counter(
    "controller_consolidation_notifications_total",
    "Placement notifications sent to consolidation engine",
    ["status"]
)
CONSOLIDATION_INTEGRATION_HEALTH = Gauge(
    "controller_consolidation_integration_health",
    "Consolidation engine integration health (1=healthy, 0=unhealthy)"
)


# ============================================================================
# gRPC Client
# ============================================================================

def _get_decision_stub():
    """Get or create decision_engine gRPC stub."""
    global _decision_stub
    if _decision_stub is None:
        channel = grpc.insecure_channel(DECISION_ENGINE_ADDR)
        _decision_stub = de_pb2_grpc.DecisionEngineStub(channel)
        logging.info(f"Connected to decision_engine at {DECISION_ENGINE_ADDR}")
    return _decision_stub


def _get_k8s_api():
    """Get or create Kubernetes API client."""
    global _k8s_api
    if _k8s_api is None:
        # Load in-cluster config (when running in pod) or local kubeconfig
        try:
            config.load_incluster_config()
            logging.info("Loaded in-cluster Kubernetes config")
        except config.ConfigException:
            config.load_kube_config()
            logging.info("Loaded local kubeconfig")

        _k8s_api = client.CoreV1Api()
    return _k8s_api


def _get_consolidation_stub():
    """Get or create consolidation_engine gRPC stub (optional integration)."""
    global _consolidation_stub
    if not _CONSOLIDATION_PROTO_AVAILABLE:
        return None
    if _consolidation_stub is None:
        channel = grpc.insecure_channel(CONSOLIDATION_ENGINE_ADDR)
        _consolidation_stub = ce_pb2_grpc.ConsolidationEngineStub(channel)
        logging.info(f"Connected to consolidation_engine at {CONSOLIDATION_ENGINE_ADDR}")
    return _consolidation_stub


# ============================================================================
# Kopf Handlers
# ============================================================================

@kopf.on.startup()
def configure(settings: kopf.OperatorSettings, **_):
    """Configure the operator on startup."""
    settings.posting.level = logging.INFO
    logging.info("GreenScale Controller starting...")
    logging.info(f"Decision Engine: {DECISION_ENGINE_ADDR}")
    logging.info(f"Skip Namespaces: {SKIP_NAMESPACES}")

    # Start Prometheus metrics server
    metrics_port = int(os.getenv("METRICS_PORT", "9000"))
    start_http_server(metrics_port)
    logging.info(f"Metrics server started on port {metrics_port}")

    # Initialize clients
    _get_decision_stub()
    _get_k8s_api()


@kopf.on.create('', 'v1', 'pods')
def pod_created(spec, name, namespace, logger, **kwargs):
    """Handle Pod creation events and schedule to optimal node.

    This handler:
    1. Checks if pod specifies greenscale-scheduler as schedulerName
    2. Checks if pod is already scheduled (has nodeName)
    3. Skips system namespaces
    4. Calls decision_engine.GetOptimalNode()
    5. Binds pod to the recommended node
    """
    logger.info(f"Pod created: {namespace}/{name}")

    # Only handle pods that explicitly request greenscale-scheduler
    scheduler_name = spec.get('schedulerName', 'default-scheduler')
    if scheduler_name != 'greenscale-scheduler':
        logger.debug(f"  ⊘ Pod uses scheduler '{scheduler_name}', skipping")
        return

    # Skip if pod already has nodeName assigned (already scheduled)
    if spec.get('nodeName'):
        logger.info(f"  ⊘ Pod already scheduled to {spec['nodeName']}, skipping")
        return

    # Skip system namespaces
    if namespace in SKIP_NAMESPACES:
        logger.info(f"  ⊘ Skipping system namespace {namespace}")
        return

    # Skip if pod has nodeSelector or nodeAffinity (let default scheduler handle it)
    if spec.get('nodeSelector') or (spec.get('affinity') and spec['affinity'].get('nodeAffinity')):
        logger.info(f"  ⊘ Pod has nodeSelector/affinity, letting default scheduler handle it")
        return

    # Extract resource requests
    resource_requests = {}
    containers = spec.get('containers', [])

    if containers:
        # Get requests from first container (simplified)
        resources = containers[0].get('resources', {}).get('requests', {})
        resource_requests = {k: str(v) for k, v in resources.items()}

    # Default resource requests if not specified
    if not resource_requests:
        resource_requests = {
            'cpu': '100m',
            'memory': '128Mi'
        }

    logger.info(f"  Resource requests: {resource_requests}")

    # Call decision_engine to get optimal node
    try:
        stub = _get_decision_stub()
        request = de_pb2.PodPlacementRequest(
            namespace=namespace,
            pod_name=name,
            resource_requests=resource_requests
        )

        response = stub.GetOptimalNode(request, timeout=10)

        # Check if we got a node recommendation
        if not response.node_name:
            logger.warning(f"  ✗ Decision engine returned no node for {namespace}/{name}")
            logger.warning(f"    Reason: {response.reason}")
            return

        selected_node = response.node_name
        logger.info(f"  → Decision engine selected: {selected_node}")
        logger.info(f"    Reason: {response.reason}")

        # Check if node needs to be powered on
        node_info = _get_node_info_from_pms(selected_node)

        if node_info and node_info.get('state', {}).get('power_state') == 'stopped':
            logger.info(f"  ⚡ Node {selected_node} is STOPPED - powering on via PMS...")
            success = _power_on_and_wait(selected_node, logger)
            if not success:
                logger.error(f"  ✗ Failed to power on {selected_node}")
                logger.error(f"    Pod will remain Pending and Kubernetes will retry")
                return
            logger.info(f"  ✓ Node {selected_node} powered on and ready")
        else:
            logger.info(f"  ✓ Node {selected_node} is already running")

        # Bind pod to the selected node
        logger.info(f"  → Binding pod to {selected_node}...")
        success = _bind_pod_to_node(namespace, name, selected_node, logger)

        if success:
            logger.info(f"  ✓ Successfully scheduled {namespace}/{name} to {selected_node}")

            # Notify consolidation engine of successful placement (optional)
            _notify_consolidation_engine(selected_node, name, namespace, logger)
        else:
            logger.error(f"  ✗ Binding failed - pod will remain Pending")

    except grpc.RpcError as e:
        logger.error(f"  ✗ gRPC error calling decision_engine: {e.code()} - {e.details()}")
    except Exception as e:
        logger.error(f"  ✗ Error scheduling pod: {e}")


def _get_node_info_from_pms(node_name: str):
    """Get node info from Power Management Service.

    Args:
        node_name: Name of the node

    Returns:
        Node info dict or None if request fails
    """
    try:
        response = requests.get(
            f"{POWER_MANAGEMENT_URL}/nodes/{node_name}",
            timeout=5
        )
        if response.status_code == 200:
            return response.json()
    except Exception:
        pass
    return None


def _power_on_and_wait(node_name: str, logger, timeout: int = 90):
    """Power on a node via PMS and wait for it to be Ready in Kubernetes.

    Args:
        node_name: Name of the node to power on
        logger: Kopf logger instance
        timeout: Maximum time to wait for node to be Ready (seconds)

    Returns:
        True if node powered on and became Ready, False otherwise
    """
    import time

    try:
        # Step 1: Power on the node via PMS
        # Note: vmEngine timeout is 120s, so we need to wait longer than that
        response = requests.post(
            f"{POWER_MANAGEMENT_URL}/nodes/{node_name}/power-on",
            timeout=150  # 120s vmEngine timeout + 30s buffer
        )

        if response.status_code != 200:
            logger.error(f"    PMS power-on request failed: {response.status_code}")
            return False

        logger.info(f"    PMS accepted power-on request for {node_name}")

        # Step 2: Wait for node to appear and become Ready in Kubernetes
        k8s_api = _get_k8s_api()
        start_time = time.time()

        while time.time() - start_time < timeout:
            try:
                node = k8s_api.read_node(node_name)

                # Check if node is Ready
                for condition in node.status.conditions or []:
                    if condition.type == "Ready" and condition.status == "True":
                        elapsed = int(time.time() - start_time)
                        logger.info(f"    Node {node_name} is Ready (took {elapsed}s)")
                        return True

            except client.exceptions.ApiException as e:
                # Node might not be visible yet
                if e.status != 404:
                    logger.warning(f"    Kubernetes API error checking node status: {e.status}")

            time.sleep(5)

        # Timeout waiting for Ready
        elapsed = int(time.time() - start_time)
        logger.warning(f"    Timeout waiting for {node_name} to be Ready (waited {elapsed}s)")
        return False

    except requests.exceptions.RequestException as e:
        logger.error(f"    Failed to communicate with PMS: {e}")
        return False
    except Exception as e:
        logger.error(f"    Unexpected error powering on node: {e}")
        return False


def _notify_consolidation_engine(node_name: str, pod_name: str, namespace: str, logger):
    """Notify consolidation engine of new pod placement (optional integration).

    This helps prevent the consolidation engine from immediately consolidating
    nodes that just received new pods.

    Args:
        node_name: Name of the node where pod was placed
        pod_name: Name of the placed pod
        namespace: Kubernetes namespace
        logger: Kopf logger instance
    """
    try:
        # Optional integration - skip if not enabled
        integration_enabled = os.getenv("CONSOLIDATION_INTEGRATION_ENABLED", "false").lower() == "true"
        if not integration_enabled:
            return

        # Get consolidation stub (cached)
        stub = _get_consolidation_stub()
        if stub is None:
            logger.debug(f"  → Consolidation engine proto not available, skipping notification")
            return

        # Send notification with short timeout (non-blocking)
        stub.NotifyPlacement(
            ce_pb2.PlacementNotification(
                node_name=node_name,
                pod_name=pod_name,
                namespace=namespace
            ),
            timeout=2.0  # Short timeout - don't block placement
        )

        # Track successful notification
        CONSOLIDATION_NOTIFICATIONS.labels(status="success").inc()
        CONSOLIDATION_INTEGRATION_HEALTH.set(1)
        logger.debug(f"  → Notified consolidation engine: {namespace}/{pod_name} on {node_name}")

    except Exception as e:
        # Log but don't fail - notification is optional
        CONSOLIDATION_NOTIFICATIONS.labels(status="failed").inc()
        CONSOLIDATION_INTEGRATION_HEALTH.set(0)
        logger.debug(f"  → Failed to notify consolidation engine (non-critical): {e}")


def _bind_pod_to_node(namespace: str, pod_name: str, node_name: str, logger):
    """Bind a pod to a specific node.

    Args:
        namespace: Pod namespace
        pod_name: Pod name
        node_name: Target node name
        logger: Kopf logger instance

    Returns:
        True if binding succeeded, False otherwise
    """
    try:
        k8s_api = _get_k8s_api()

        # Create a Binding object
        binding = client.V1Binding(
            api_version="v1",
            kind="Binding",
            metadata=client.V1ObjectMeta(
                name=pod_name,
                namespace=namespace
            ),
            target=client.V1ObjectReference(
                api_version="v1",
                kind="Node",
                name=node_name
            )
        )

        # Create the binding
        k8s_api.create_namespaced_binding(
            namespace=namespace,
            body=binding
        )

        logger.info(f"  ✓ Pod {namespace}/{pod_name} bound to node {node_name}")
        return True

    except client.exceptions.ApiException as e:
        logger.error(f"  ✗ Failed to bind pod: {e.status} - {e.reason}")
        logger.error(f"    Response: {e.body}")
        return False
    except Exception as e:
        logger.error(f"  ✗ Unexpected error binding pod: {e}")
        return False


@kopf.on.update('', 'v1', 'pods')
def pod_updated(spec, name, namespace, logger, **kwargs):
    """Handle Pod update events (currently just logging)."""
    logger.debug(f"Pod updated: {namespace}/{name}")

