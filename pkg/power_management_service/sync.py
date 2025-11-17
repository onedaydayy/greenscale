"""VM state synchronization logic.

This module handles synchronization between actual VM states (from vmEngine)
and the power states stored in etcd. This prevents state drift from manual
VM operations, system restarts, or crashes.
"""

import logging
from typing import Dict, List, Any
from prometheus_client import Counter, Histogram

from services import NodeService
from vmengine_client import get_vmengine_client

# Prometheus metrics
SYNC_OPERATIONS = Counter(
    "pms_sync_operations_total",
    "VM state sync operations",
    ["status"]
)
STATE_MISMATCHES = Counter(
    "pms_state_mismatches_detected_total",
    "State mismatches detected and corrected"
)
VM_MISSING = Counter(
    "pms_vm_missing_total",
    "VMs unregistered due to missing from Multipass",
    ["node_id"]
)
SYNC_DURATION = Histogram(
    "pms_sync_duration_seconds",
    "Time taken for sync operation"
)

logger = logging.getLogger(__name__)


def map_multipass_state(multipass_state: str) -> str:
    """Map Multipass VM states to PMS power states.

    Args:
        multipass_state: State from Multipass (Running, Stopped, Suspended, etc.)

    Returns:
        PMS power state: "running" or "stopped"
    """
    if multipass_state == "Running":
        return "running"
    elif multipass_state in ["Stopped", "Suspended", "Deleted"]:
        return "stopped"
    else:
        logger.warning(f"Unknown Multipass state: {multipass_state}, treating as stopped")
        return "stopped"


@SYNC_DURATION.time()
def sync_vm_states(node_service: NodeService) -> Dict[str, Any]:
    """Synchronize etcd power states with actual VM states from vmEngine.

    This function:
    1. Queries all registered nodes from etcd
    2. Queries all VMs from vmEngine
    3. Compares states and corrects any mismatches
    4. Unregisters nodes whose VMs don't exist in Multipass

    Args:
        node_service: NodeService instance with etcd client

    Returns:
        Dict with sync results:
            - nodes_checked: Number of nodes processed
            - mismatches_found: Number of state corrections made
            - nodes_unregistered: Number of nodes removed (VM missing)
            - errors: Number of errors encountered
    """
    nodes_checked = 0
    mismatches_found = 0
    nodes_unregistered = 0
    errors = 0

    try:
        # Step 1: Get all registered nodes from etcd
        node_ids = node_service.list_nodes()
        logger.debug(f"Checking {len(node_ids)} registered nodes")

        # Step 2: Get all VMs from vmEngine
        try:
            vmengine = get_vmengine_client()
            vms_list = vmengine.list_vms()

            if not vms_list:
                logger.warning("vmEngine returned empty VM list")
                # Empty list could be valid (no VMs) or error - continue and let nodes get unregistered if needed

            # Parse VM list into lookup dict: vm_name -> vm_state
            vm_states: Dict[str, str] = {}
            for vm in vms_list:
                if isinstance(vm, dict) and "name" in vm and "state" in vm:
                    vm_states[vm["name"]] = vm["state"]

            logger.debug(f"Found {len(vm_states)} VMs in Multipass")

        except Exception as e:
            logger.error(f"Failed to query vmEngine: {e}", exc_info=True)
            SYNC_OPERATIONS.labels(status="failure").inc()
            return {
                "nodes_checked": 0,
                "mismatches_found": 0,
                "nodes_unregistered": 0,
                "errors": 1,
                "error_message": str(e)
            }

        # Step 3: Compare each node's state
        for node_id in node_ids:
            try:
                nodes_checked += 1

                # Get node info from etcd
                node_info = node_service.get_node(node_id)
                if node_info is None:
                    logger.warning(f"Node {node_id} not found in etcd (race condition?)")
                    errors += 1
                    continue

                vm_name = node_info.metadata.multipass_vm_name
                etcd_state = node_info.state.power_state

                # Check if VM exists in Multipass
                if vm_name not in vm_states:
                    logger.warning(
                        f"VM {vm_name} for node {node_id} not found in Multipass, "
                        f"unregistering node from etcd"
                    )
                    try:
                        node_service.delete_node(node_id)
                        nodes_unregistered += 1
                        VM_MISSING.labels(node_id=node_id).inc()
                    except Exception as e:
                        logger.error(f"Failed to unregister node {node_id}: {e}")
                        errors += 1
                    continue

                # Compare states
                actual_multipass_state = vm_states[vm_name]
                expected_pms_state = map_multipass_state(actual_multipass_state)

                if etcd_state != expected_pms_state:
                    # Mismatch detected - sync etcd to match actual VM state
                    logger.info(
                        f"State mismatch for {node_id} (VM: {vm_name}): "
                        f"etcd='{etcd_state}' vs actual='{expected_pms_state}' "
                        f"(Multipass: {actual_multipass_state}), syncing etcd to match VM..."
                    )

                    try:
                        node_service.update_state(
                            node_id,
                            expected_pms_state,
                            increment_boot_count=False  # Don't increment on sync correction
                        )
                        mismatches_found += 1
                        STATE_MISMATCHES.inc()
                        logger.info(f"Successfully synced {node_id}: {etcd_state} -> {expected_pms_state}")
                    except Exception as e:
                        logger.error(f"Failed to update state for {node_id}: {e}")
                        errors += 1
                else:
                    # State matches - confirm sync
                    logger.debug(f"Node {node_id} state in sync: etcd={etcd_state}, VM={actual_multipass_state}")

            except Exception as e:
                logger.error(f"Error processing node {node_id}: {e}", exc_info=True)
                errors += 1
                continue

        # Record success
        SYNC_OPERATIONS.labels(status="success").inc()

        result = {
            "nodes_checked": nodes_checked,
            "mismatches_found": mismatches_found,
            "nodes_unregistered": nodes_unregistered,
            "errors": errors
        }

        if mismatches_found > 0 or nodes_unregistered > 0:
            logger.info(f"Sync completed: {result}")
        else:
            logger.debug(f"Sync completed: {result}")

        return result

    except Exception as e:
        logger.error(f"Sync operation failed: {e}", exc_info=True)
        SYNC_OPERATIONS.labels(status="failure").inc()
        return {
            "nodes_checked": nodes_checked,
            "mismatches_found": mismatches_found,
            "nodes_unregistered": nodes_unregistered,
            "errors": errors + 1,
            "error_message": str(e)
        }
