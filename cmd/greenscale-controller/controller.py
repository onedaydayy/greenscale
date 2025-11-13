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


# ============================================================================
# Proto Import (pre-compiled in Docker image)
# ============================================================================

# Import generated modules (compiled at Docker build time)
import decision_engine_pb2 as de_pb2
import decision_engine_pb2_grpc as de_pb2_grpc


# ============================================================================
# Configuration
# ============================================================================

DECISION_ENGINE_ADDR = os.getenv(
    "DECISION_ENGINE_ADDR",
    "decision-engine.greenscale.svc.cluster.local:50051"
)

POWER_MANAGEMENT_URL = os.getenv(
    "POWER_MANAGEMENT_URL",
    "http://power-management-service.greenscale.svc.cluster.local:8000"
)

# Namespaces to skip (system namespaces)
SKIP_NAMESPACES = {'kube-system', 'kube-public', 'kube-node-lease', 'greenscale', 'monitoring', 'datastore'}

# Global gRPC channel and stub
_decision_stub = None
_k8s_api = None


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

        if not response.node_name:
            logger.warning(f"  ✗ Decision engine returned no node for {namespace}/{name}")
            return

        logger.info(f"  ✓ Decision engine selected: {response.node_name}")
        logger.info(f"    Reason: {response.reason}")

        # Check if node needs to be powered on, and power it on if needed
        _ensure_node_powered_on(response.node_name, logger)

        # Bind pod to the selected node
        _bind_pod_to_node(namespace, name, response.node_name, logger)

    except grpc.RpcError as e:
        logger.error(f"  ✗ gRPC error calling decision_engine: {e.code()} - {e.details()}")
    except Exception as e:
        logger.error(f"  ✗ Error scheduling pod: {e}")


def _ensure_node_powered_on(node_name: str, logger):
    """Check if node is powered on, and power it on if stopped.

    Args:
        node_name: Name of the node (matches node_id in power management service)
        logger: Kopf logger instance
    """
    try:
        # Get node info from power management service
        response = requests.get(
            f"{POWER_MANAGEMENT_URL}/nodes/{node_name}",
            timeout=5
        )

        if response.status_code == 404:
            logger.warning(f"  ⚠ Node {node_name} not registered in power management service")
            return

        if response.status_code != 200:
            logger.error(f"  ✗ Failed to get node info: {response.status_code}")
            return

        node_info = response.json()
        power_state = node_info.get('state', {}).get('power_state', 'unknown')

        if power_state == 'stopped':
            logger.info(f"  → Node {node_name} is stopped, powering on...")

            # Power on the node
            power_response = requests.post(
                f"{POWER_MANAGEMENT_URL}/nodes/{node_name}/power-on",
                timeout=10
            )

            if power_response.status_code == 200:
                result = power_response.json()
                logger.info(f"  ✓ Node {node_name} powered on: {result.get('message', 'success')}")
            else:
                logger.error(f"  ✗ Failed to power on node {node_name}: {power_response.status_code}")

        elif power_state == 'running':
            logger.info(f"  ✓ Node {node_name} is already running")
        else:
            logger.warning(f"  ⚠ Node {node_name} has unknown power state: {power_state}")

    except requests.exceptions.Timeout:
        logger.error(f"  ✗ Timeout connecting to power management service")
    except requests.exceptions.RequestException as e:
        logger.error(f"  ✗ Error communicating with power management service: {e}")
    except Exception as e:
        logger.error(f"  ✗ Unexpected error ensuring node power: {e}")


def _bind_pod_to_node(namespace: str, pod_name: str, node_name: str, logger):
    """Bind a pod to a specific node.

    Args:
        namespace: Pod namespace
        pod_name: Pod name
        node_name: Target node name
        logger: Kopf logger instance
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
            body=binding,
            _preload_content=False
        )

        logger.info(f"  ✓ Pod {namespace}/{pod_name} bound to node {node_name}")

    except client.exceptions.ApiException as e:
        logger.error(f"  ✗ Failed to bind pod: {e.status} - {e.reason}")
        logger.error(f"    Response: {e.body}")
    except Exception as e:
        logger.error(f"  ✗ Unexpected error binding pod: {e}")


@kopf.on.update('', 'v1', 'pods')
def pod_updated(spec, name, namespace, logger, **kwargs):
    """Handle Pod update events (currently just logging)."""
    logger.debug(f"Pod updated: {namespace}/{name}")

