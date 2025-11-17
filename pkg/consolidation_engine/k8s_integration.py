# Kubernetes Integration for Pod Migration
# Production-ready pod migration without simulation fallback

import logging
import os
import time
from typing import List, Tuple

try:
    from kubernetes import client, config
    K8S_AVAILABLE = True
except ImportError:
    K8S_AVAILABLE = False
    logging.error(
        "kubernetes library not installed. Consolidation engine requires kubernetes library for production use. "
        "Install with: pip install kubernetes>=28.0.0"
    )

# Namespaces excluded from consolidation operations
# These namespaces contain critical system components that should never be evicted
# This matches the controller's SKIP_NAMESPACES to ensure consistency across GreenScale
RESERVED_NAMESPACES = frozenset({
    'kube-system',      # Kubernetes core services (DNS, proxy, scheduler, etc.)
    'kube-public',      # Kubernetes public resources
    'kube-node-lease',  # Kubernetes node heartbeat mechanism
    'greenscale',       # GreenScale control plane (decision-engine, consolidation-engine, etc.)
    'monitoring',       # Observability stack (Prometheus, Grafana, exporters)
    'datastore',        # State database (etcd cluster)
})

# Default termination timeout (5 minutes)
DEFAULT_TERMINATION_TIMEOUT = int(os.getenv("POD_TERMINATION_TIMEOUT", "300"))


def get_nodes_hosting_reserved_namespaces() -> set:
    """Get nodes currently hosting pods in reserved namespaces.

    These nodes should NEVER be selected for consolidation to protect
    critical infrastructure (GreenScale control plane, monitoring, datastore).

    This function queries the Kubernetes API to find all nodes that are
    currently running pods in any of the RESERVED_NAMESPACES. These nodes
    will be excluded from consolidation decisions to ensure system stability.

    IMPORTANT: Customer nodes (labeled greenscale.io/node-type=customer) are
    ALWAYS eligible for consolidation, even if they have system pods like
    kube-proxy or node-exporter. Only core infrastructure nodes are protected.

    Returns:
        Set of node names hosting reserved namespace pods. Returns empty set
        if kubernetes library is unavailable or if an error occurs (fail-safe).

    Raises:
        RuntimeError: If kubernetes library not available
    """
    if not K8S_AVAILABLE:
        logging.warning(
            "Kubernetes library not available. Cannot filter nodes by reserved namespaces. "
            "All nodes will be eligible for consolidation (unsafe)."
        )
        return set()

    try:
        config.load_incluster_config()
        v1 = client.CoreV1Api()

        # First, get all customer nodes (these should NEVER be excluded from consolidation)
        customer_nodes = set()
        try:
            nodes = v1.list_node(label_selector="greenscale.io/node-type=customer")
            customer_nodes = {node.metadata.name for node in nodes.items}
            logging.info(f"Found {len(customer_nodes)} customer nodes (always eligible for consolidation): {sorted(customer_nodes)}")
        except client.exceptions.ApiException as e:
            logging.warning(f"Could not list customer nodes: {e}")

        reserved_nodes = set()

        # Query pods in each reserved namespace to find their host nodes
        for namespace in RESERVED_NAMESPACES:
            try:
                pods = v1.list_namespaced_pod(namespace)
                for pod in pods.items:
                    # Only count Running/Pending pods with assigned nodes
                    if pod.spec.node_name and pod.status.phase in ('Running', 'Pending'):
                        # CRITICAL: Never exclude customer nodes, even if they have system pods
                        if pod.spec.node_name not in customer_nodes:
                            reserved_nodes.add(pod.spec.node_name)
                            logging.debug(
                                f"Node {pod.spec.node_name} hosts reserved pod "
                                f"{namespace}/{pod.metadata.name} (phase: {pod.status.phase})"
                            )
                        else:
                            logging.debug(
                                f"Ignoring reserved pod {namespace}/{pod.metadata.name} on customer node {pod.spec.node_name}"
                            )
            except client.exceptions.ApiException as e:
                logging.warning(f"Could not list pods in namespace {namespace}: {e}")
                # Continue checking other namespaces
                continue

        if reserved_nodes:
            logging.info(
                f"Found {len(reserved_nodes)} nodes hosting reserved namespaces "
                f"(will be excluded from consolidation): {sorted(reserved_nodes)}"
            )
        else:
            logging.info("No nodes currently hosting reserved namespace pods (or all are customer nodes)")

        return reserved_nodes

    except Exception as e:
        logging.error(f"Failed to query nodes hosting reserved namespaces: {e}")
        # Fail-safe: return empty set to avoid blocking all consolidation
        # This is safer than raising an exception that would crash the service
        return set()


def wait_for_pods_termination(
    v1: client.CoreV1Api,
    pods_to_wait: List[Tuple[str, str]],
    timeout: int = DEFAULT_TERMINATION_TIMEOUT
) -> List[Tuple[str, str]]:
    """Wait for pods to terminate with timeout.

    Args:
        v1: Kubernetes CoreV1Api client
        pods_to_wait: List of (namespace, pod_name) tuples to wait for
        timeout: Maximum time to wait in seconds (default: 300s/5min)

    Returns:
        List of (namespace, pod_name) tuples that did not terminate within timeout
    """
    if not pods_to_wait:
        return []

    start_time = time.time()
    remaining_pods = set(pods_to_wait)

    logging.info(f"Waiting for {len(remaining_pods)} pods to terminate (timeout: {timeout}s)")

    while remaining_pods and (time.time() - start_time) < timeout:
        for namespace, pod_name in list(remaining_pods):
            try:
                # Try to read the pod - if it's gone, 404 is raised
                v1.read_namespaced_pod(pod_name, namespace)
                # Pod still exists, check if it's terminating
                logging.debug(f"Pod {namespace}/{pod_name} still exists, waiting...")
            except client.exceptions.ApiException as e:
                if e.status == 404:
                    # Pod deleted successfully
                    logging.info(f"Pod {namespace}/{pod_name} terminated successfully")
                    remaining_pods.remove((namespace, pod_name))
                else:
                    # Other API error, log but keep waiting
                    logging.warning(f"Error checking pod {namespace}/{pod_name}: {e}")

        if remaining_pods:
            time.sleep(2)  # Poll every 2 seconds

    elapsed = time.time() - start_time
    if remaining_pods:
        logging.warning(
            f"{len(remaining_pods)} pods did not terminate within {timeout}s (elapsed: {elapsed:.1f}s): "
            f"{list(remaining_pods)}"
        )
    else:
        logging.info(f"All pods terminated successfully in {elapsed:.1f}s")

    return list(remaining_pods)


def migrate_pods(source_node: str, target_node: str) -> dict:
    """Migrate pods from source node to target node with production-grade safety.

    This function performs the following steps:
    1. Validates kubernetes library is available
    2. Cordons the source node (prevents new pod scheduling)
    3. Lists all pods on the source node
    4. Evicts pods with PDB-aware retry logic (excluding reserved namespaces)
    5. Waits for pods to terminate (with timeout)
    6. Uncordons node if migration fails (restores capacity)

    Args:
        source_node: Node to evacuate pods from
        target_node: Target node preference (note: K8s scheduler makes final decision)

    Returns:
        Dictionary with migration results:
        {
            'success': bool,  # Overall success (cordoned + evicted + terminated)
            'cordoned': int,  # Number of nodes cordoned (0 or 1)
            'pods_migrated': int,  # Successfully evicted pods
            'pods_evicted': int,  # Same as pods_migrated
            'pods_failed': int,  # Failed evictions (including PDB blocks after retries)
            'pods_skipped': int,  # Pods in reserved namespaces
            'pods_stuck': int,  # Pods that didn't terminate within timeout (optional)
            'error': str or None  # Error message if failed
        }

    Raises:
        RuntimeError: If kubernetes library not available
    """
    if not K8S_AVAILABLE:
        error_msg = (
            "Kubernetes library not available. Cannot perform pod migration. "
            "Install with: pip install kubernetes>=28.0.0"
        )
        logging.error(error_msg)
        raise RuntimeError(error_msg)

    result = {
        'success': False,
        'cordoned': 0,
        'pods_migrated': 0,
        'pods_evicted': 0,
        'pods_failed': 0,
        'pods_skipped': 0,
        'pods_standalone': 0,  # Standalone pods without controllers (would be obliterated)
        'error': None
    }

    try:
        # Load in-cluster config when running in k8s
        config.load_incluster_config()
        v1 = client.CoreV1Api()

        # Step 1: Verify source node exists
        try:
            v1.read_node(source_node)
        except client.exceptions.ApiException as e:
            if e.status == 404:
                error_msg = f"Source node {source_node} not found in cluster"
                logging.error(error_msg)
                result['error'] = error_msg
                return result
            raise

        # Step 2: Cordon source node (prevent new pods)
        body = client.V1Node(
            spec=client.V1NodeSpec(unschedulable=True)
        )
        v1.patch_node(source_node, body)
        logging.info(f"Cordoned node {source_node}")
        result['cordoned'] = 1

        # Step 3: Get all pods on source node
        pods = v1.list_pod_for_all_namespaces(
            field_selector=f"spec.nodeName={source_node}"
        )

        logging.info(f"Found {len(pods.items)} total pods on {source_node}")

        # Step 4: Evict pods with PDB-aware retry logic
        # Skip pods in reserved namespaces to protect critical infrastructure
        # Skip standalone pods (no owner references) to prevent data loss
        evicted_pods = []  # Track successfully evicted pods for termination wait
        max_retries = 3  # Retry PDB-blocked evictions

        for pod in pods.items:
            # Skip pods in reserved namespaces
            if pod.metadata.namespace in RESERVED_NAMESPACES:
                logging.debug(f"Skipping pod {pod.metadata.namespace}/{pod.metadata.name} in reserved namespace")
                result['pods_skipped'] += 1
                continue

            # CRITICAL: Skip standalone pods without owner references
            # These pods won't be rescheduled and will be permanently lost
            if not pod.metadata.owner_references:
                logging.warning(
                    f"Skipping standalone pod {pod.metadata.namespace}/{pod.metadata.name} "
                    f"(no owner - would be obliterated if evicted)"
                )
                result['pods_skipped'] += 1
                result['pods_standalone'] += 1  # Track separately to block consolidation
                continue

            # Only evict pods managed by controllers (Deployment, ReplicaSet, StatefulSet, DaemonSet, Job)
            owner_kinds = {ref.kind for ref in pod.metadata.owner_references}
            safe_owner_kinds = {'ReplicaSet', 'Deployment', 'StatefulSet', 'DaemonSet', 'Job', 'ReplicationController'}

            if not owner_kinds.intersection(safe_owner_kinds):
                logging.warning(
                    f"Skipping pod {pod.metadata.namespace}/{pod.metadata.name} "
                    f"with unsupported owner types: {owner_kinds}"
                )
                result['pods_skipped'] += 1
                result['pods_standalone'] += 1  # Treat unsupported owners as standalone (unsafe)
                continue

            # Safe to evict - has owner that will recreate it
            logging.debug(
                f"Pod {pod.metadata.namespace}/{pod.metadata.name} has safe owner: {owner_kinds} - will evict"
            )

            evicted = False

            # Retry loop for PDB-blocked evictions
            for attempt in range(max_retries):
                try:
                    eviction = client.V1Eviction(
                        metadata=client.V1ObjectMeta(
                            name=pod.metadata.name,
                            namespace=pod.metadata.namespace
                        )
                    )
                    v1.create_namespaced_pod_eviction(
                        name=pod.metadata.name,
                        namespace=pod.metadata.namespace,
                        body=eviction
                    )
                    logging.info(f"Evicted pod {pod.metadata.namespace}/{pod.metadata.name}")
                    result['pods_migrated'] += 1
                    result['pods_evicted'] += 1
                    evicted_pods.append((pod.metadata.namespace, pod.metadata.name))
                    evicted = True
                    break  # Success, exit retry loop

                except client.exceptions.ApiException as e:
                    if e.status == 429:  # PodDisruptionBudget blocking eviction
                        if attempt < max_retries - 1:
                            wait_time = 2 ** attempt  # Exponential backoff: 1s, 2s, 4s
                            logging.info(
                                f"PDB blocked eviction of {pod.metadata.namespace}/{pod.metadata.name}, "
                                f"retrying in {wait_time}s (attempt {attempt + 1}/{max_retries})"
                            )
                            time.sleep(wait_time)
                        else:
                            logging.warning(
                                f"PDB blocked eviction of {pod.metadata.namespace}/{pod.metadata.name} "
                                f"after {max_retries} attempts"
                            )
                            result['pods_failed'] += 1
                    else:
                        # Other API error (not PDB-related)
                        logging.warning(
                            f"Could not evict {pod.metadata.namespace}/{pod.metadata.name}: "
                            f"HTTP {e.status} - {e.reason}"
                        )
                        result['pods_failed'] += 1
                        break  # Don't retry non-PDB errors

                except Exception as e:
                    # Unexpected exception
                    logging.warning(f"Could not evict {pod.metadata.namespace}/{pod.metadata.name}: {e}")
                    result['pods_failed'] += 1
                    break  # Don't retry unexpected errors

            if not evicted and attempt == max_retries - 1:
                # Failed after all retries
                pass

        # Step 5: Wait for evicted pods to terminate
        if evicted_pods:
            logging.info(f"Waiting for {len(evicted_pods)} evicted pods to terminate...")
            stuck_pods = wait_for_pods_termination(v1, evicted_pods)

            if stuck_pods:
                logging.error(
                    f"{len(stuck_pods)} pods did not terminate within timeout on {source_node}: "
                    f"{stuck_pods}"
                )
                result['pods_stuck'] = len(stuck_pods)
                result['success'] = False  # Migration failed if pods stuck
            else:
                logging.info(f"All evicted pods terminated successfully on {source_node}")
                # Success if we cordoned, evicted pods, and they all terminated
                result['success'] = result['cordoned'] == 1 and result['pods_failed'] == 0
        else:
            # No pods to evict (all in reserved namespaces or none on node)
            result['success'] = result['cordoned'] == 1 and result['pods_failed'] == 0

        logging.info(
            f"Migration summary for {source_node}: "
            f"{result['pods_migrated']} migrated, "
            f"{result['pods_failed']} failed, "
            f"{result['pods_skipped']} skipped, "
            f"{result.get('pods_stuck', 0)} stuck"
        )

        # Uncordon node if migration failed
        if not result['success']:
            logging.warning(f"Migration failed for {source_node}, uncordoning node to restore capacity")
            if uncordon_node(source_node):
                logging.info(f"Successfully uncordoned {source_node}")
            else:
                logging.error(f"Failed to uncordon {source_node} - manual intervention required")

        return result

    except Exception as e:
        error_msg = f"Failed to migrate pods from {source_node}: {e}"
        logging.error(error_msg)
        result['error'] = error_msg

        # Uncordon node on exception to restore capacity
        logging.warning(f"Exception during migration, uncordoning {source_node}")
        if uncordon_node(source_node):
            logging.info(f"Successfully uncordoned {source_node} after exception")
        else:
            logging.error(f"Failed to uncordon {source_node} after exception - manual intervention required")

        return result

def migrate_pods_from_node(source_node: str, target_node: str) -> dict:
    """Alias for migrate_pods for backward compatibility.

    Returns:
        Migration result dictionary (see migrate_pods documentation)
    """
    return migrate_pods(source_node, target_node)


def apply_consolidation_cooldown_taint(node_name: str, cooldown_minutes: int = 3) -> bool:
    """Apply a temporary cooldown taint to prevent immediate re-scheduling after consolidation.

    This taint blocks the decision engine from scheduling new pods onto a node that was
    just evacuated, preventing thrashing where:
    1. Node gets evacuated and powered down
    2. Uncordoned after success
    3. Decision engine immediately schedules new pods there
    4. Requires another consolidation cycle

    The cooldown taint expires after a configurable duration and is automatically
    removed by the consolidation engine's periodic analysis.

    Args:
        node_name: Name of the node to taint
        cooldown_minutes: Duration to block scheduling (default: 3 minutes)

    Returns:
        True if successful, False otherwise

    Raises:
        RuntimeError: If kubernetes library not available
    """
    if not K8S_AVAILABLE:
        error_msg = (
            "Kubernetes library not available. Cannot apply cooldown taint. "
            "Install with: pip install kubernetes>=28.0.0"
        )
        logging.error(error_msg)
        raise RuntimeError(error_msg)

    try:
        config.load_incluster_config()
        v1 = client.CoreV1Api()

        # Read current node
        node = v1.read_node(node_name)

        # Calculate expiration timestamp (Unix timestamp - no colons allowed in taint values!)
        from datetime import datetime, timedelta
        import time as time_module
        expiration = datetime.utcnow() + timedelta(minutes=cooldown_minutes)
        expiration_unix = int(expiration.timestamp())  # Unix timestamp (integer, no special chars)

        # Add cooldown taint with Unix timestamp as value
        cooldown_taint = client.V1Taint(
            key="greenscale.io/consolidation-cooldown",
            value=str(expiration_unix),  # Must be string, but no colons/special chars
            effect="NoSchedule"
        )

        # Append to existing taints
        taints = node.spec.taints or []

        # Remove any existing cooldown taints first
        taints = [t for t in taints if t.key != "greenscale.io/consolidation-cooldown"]
        taints.append(cooldown_taint)

        # Patch node with new taint
        body = client.V1Node(
            spec=client.V1NodeSpec(taints=taints)
        )
        v1.patch_node(node_name, body)

        expiration_readable = expiration.strftime("%Y-%m-%d %H:%M:%S UTC")
        logging.info(
            f"Applied consolidation cooldown taint to {node_name} "
            f"(expires in {cooldown_minutes} minutes at {expiration_readable}, unix={expiration_unix})"
        )
        return True

    except Exception as e:
        logging.error(f"Failed to apply cooldown taint to {node_name}: {e}")
        return False


def remove_expired_cooldown_taints() -> int:
    """Remove consolidation cooldown taints that have expired.

    This function is called periodically by the consolidation engine to clean up
    expired cooldown taints, allowing nodes to participate in scheduling again.

    Returns:
        Number of nodes with expired taints removed
    """
    if not K8S_AVAILABLE:
        return 0

    try:
        config.load_incluster_config()
        v1 = client.CoreV1Api()

        from datetime import datetime

        # Get all nodes with cooldown taint
        nodes = v1.list_node()
        removed_count = 0

        for node in nodes.items:
            if not node.spec.taints:
                continue

            # Find cooldown taint
            cooldown_taint = None
            for taint in node.spec.taints:
                if taint.key == "greenscale.io/consolidation-cooldown":
                    cooldown_taint = taint
                    break

            if not cooldown_taint:
                continue

            # Parse expiration timestamp from taint value (Unix timestamp)
            try:
                expiration_unix = int(cooldown_taint.value)
                expiration = datetime.fromtimestamp(expiration_unix, tz=None)  # UTC
                now = datetime.utcnow()

                if now >= expiration:
                    # Cooldown expired, remove taint
                    updated_taints = [
                        t for t in node.spec.taints
                        if t.key != "greenscale.io/consolidation-cooldown"
                    ]

                    body = client.V1Node(
                        spec=client.V1NodeSpec(
                            taints=updated_taints if updated_taints else None
                        )
                    )
                    v1.patch_node(node.metadata.name, body)

                    expiration_readable = expiration.strftime("%Y-%m-%d %H:%M:%S UTC")
                    logging.info(
                        f"Removed expired cooldown taint from {node.metadata.name} "
                        f"(expired at {expiration_readable})"
                    )
                    removed_count += 1
                else:
                    # Still cooling down
                    remaining = (expiration - now).total_seconds() / 60
                    logging.debug(
                        f"Node {node.metadata.name} still in cooldown "
                        f"({remaining:.1f} minutes remaining)"
                    )

            except Exception as e:
                logging.warning(
                    f"Could not parse cooldown taint value for {node.metadata.name}: {e}"
                )

        return removed_count

    except Exception as e:
        logging.error(f"Failed to remove expired cooldown taints: {e}")
        return 0


def uncordon_customer_nodes_after_consolidation() -> int:
    """Uncordon all Ready customer nodes after successful consolidation.

    This ensures that customer nodes that received evacuated workloads
    are made schedulable again, allowing new pods to be placed.

    Returns:
        Number of nodes successfully uncordoned

    Raises:
        RuntimeError: If kubernetes library not available
    """
    if not K8S_AVAILABLE:
        error_msg = (
            "Kubernetes library not available. Cannot uncordon nodes. "
            "Install with: pip install kubernetes>=28.0.0"
        )
        logging.error(error_msg)
        raise RuntimeError(error_msg)

    try:
        config.load_incluster_config()
        v1 = client.CoreV1Api()

        # Get all customer nodes (labeled greenscale.io/node-type=customer)
        nodes = v1.list_node(label_selector="greenscale.io/node-type=customer")

        uncordoned_count = 0

        for node in nodes.items:
            node_name = node.metadata.name

            # Only uncordon Ready nodes (skip NotReady/powered-down nodes)
            node_ready = False
            if node.status and node.status.conditions:
                for condition in node.status.conditions:
                    if condition.type == "Ready":
                        node_ready = (condition.status == "True")
                        break

            if not node_ready:
                logging.debug(f"Skipping NotReady node {node_name} (powered down)")
                continue

            # Check if node is currently cordoned
            if node.spec.unschedulable:
                logging.info(f"Uncordoning customer node {node_name} after consolidation")
                if uncordon_node(node_name):
                    uncordoned_count += 1
            else:
                logging.debug(f"Node {node_name} already schedulable (not cordoned)")

        if uncordoned_count > 0:
            logging.info(
                f"✓ Uncordoned {uncordoned_count} customer nodes after consolidation "
                f"(allows new pods to schedule)"
            )

        return uncordoned_count

    except Exception as e:
        logging.error(f"Failed to uncordon customer nodes: {e}")
        return 0


def uncordon_node(node_name: str) -> bool:
    """Make node schedulable again (remove cordon).

    Args:
        node_name: Name of the node to uncordon

    Returns:
        True if successful, False otherwise

    Raises:
        RuntimeError: If kubernetes library not available
    """
    if not K8S_AVAILABLE:
        error_msg = (
            "Kubernetes library not available. Cannot uncordon node. "
            "Install with: pip install kubernetes>=28.0.0"
        )
        logging.error(error_msg)
        raise RuntimeError(error_msg)

    try:
        config.load_incluster_config()
        v1 = client.CoreV1Api()

        # Read current node state to check for taints
        node = v1.read_node(node_name)

        # Remove unschedulable taint if present
        taints = node.spec.taints or []
        updated_taints = [
            taint for taint in taints
            if taint.key != "node.kubernetes.io/unschedulable"
        ]

        # Patch node to make it schedulable and remove taint
        body = client.V1Node(
            spec=client.V1NodeSpec(
                unschedulable=False,
                taints=updated_taints if updated_taints else None  # None removes all if empty
            )
        )
        v1.patch_node(node_name, body)
        logging.info(f"Uncordoned node {node_name} (removed unschedulable flag and taint)")
        return True
    except Exception as e:
        logging.error(f"Failed to uncordon {node_name}: {e}")
        return False
