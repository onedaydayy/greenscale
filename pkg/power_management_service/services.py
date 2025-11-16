"""Business logic for node management."""
import json
from datetime import datetime
from typing import List, Optional, Tuple
import etcd3
from fastapi import HTTPException
import logging

from models import NodeMetadata, NodeState, NodeInfo, NodeRegistration
from config import settings
from vmengine_client import get_vmengine_client


class NodeService:
    """Service class for managing nodes in etcd."""

    def __init__(self, etcd_client: etcd3.Etcd3Client):
        """Initialize the NodeService with an etcd client.

        Args:
            etcd_client: Initialized etcd3 client instance
        """
        self.client = etcd_client
        self.prefix = settings.ETCD_PREFIX

    def _get_metadata_key(self, node_id: str) -> str:
        """Get etcd key for node metadata."""
        return f"{self.prefix}/{node_id}/metadata"

    def _get_state_key(self, node_id: str) -> str:
        """Get etcd key for node state."""
        return f"{self.prefix}/{node_id}/state"

    def get_node(self, node_id: str) -> Optional[NodeInfo]:
        """Retrieve node information from etcd.

        Args:
            node_id: Unique identifier for the node

        Returns:
            NodeInfo if found, None otherwise
        """
        try:
            # Get metadata
            metadata_value, _ = self.client.get(self._get_metadata_key(node_id))
            if not metadata_value:
                return None

            metadata_dict = json.loads(metadata_value.decode("utf-8"))
            metadata = NodeMetadata(**metadata_dict)

            # Get state
            state_value, _ = self.client.get(self._get_state_key(node_id))
            if state_value:
                state_dict = json.loads(state_value.decode("utf-8"))
                state = NodeState(**state_dict)
            else:
                # Default state if not found
                state = NodeState(
                    power_state="stopped",
                    last_state_change=datetime.utcnow().isoformat(),
                    boot_count=0,
                )

            return NodeInfo(node_id=node_id, metadata=metadata, state=state)
        except Exception as e:
            print(f"[NodeService] Error retrieving node {node_id}: {e}")
            return None

    def register_node(self, registration: NodeRegistration) -> NodeInfo:
        """Register a new node with metadata.

        Args:
            registration: Node registration data

        Returns:
            NodeInfo for the newly registered node

        Raises:
            HTTPException: If node already exists
        """
        node_id = registration.node_id

        # Check if node already exists
        if self.get_node(node_id):
            raise HTTPException(
                status_code=409, detail=f"Node {node_id} already exists"
            )

        # Create node metadata
        metadata = NodeMetadata(
            node_id=node_id,
            multipass_vm_name=registration.multipass_vm_name,
            ipmi_address=registration.ipmi_address,
            zone=registration.zone,
            location=registration.location,
            hvac_zone=registration.hvac_zone,
            hardware=registration.hardware,
        )

        # Create initial state (stopped)
        state = NodeState(
            power_state="stopped",
            last_state_change=datetime.utcnow().isoformat(),
            boot_count=0,
        )

        # Save to etcd
        self._save_node(node_id, metadata, state)
        print(f"[NodeService] Registered new node: {node_id}")

        return NodeInfo(node_id=node_id, metadata=metadata, state=state)

    def _save_node(self, node_id: str, metadata: NodeMetadata, state: NodeState):
        """Save node information to etcd."""
        try:
            # Save metadata
            self.client.put(
                self._get_metadata_key(node_id),
                json.dumps(metadata.dict()).encode("utf-8"),
            )

            # Save state
            self.client.put(
                self._get_state_key(node_id),
                json.dumps(state.dict()).encode("utf-8"),
            )
        except Exception as e:
            print(f"[NodeService] Error saving node {node_id}: {e}")
            raise HTTPException(
                status_code=500, detail=f"Failed to save node {node_id}"
            )

    def update_state(
        self, node_id: str, new_power_state: str, increment_boot_count: bool = False
    ) -> NodeState:
        """Update node power state in etcd.

        Args:
            node_id: Node identifier
            new_power_state: New power state ("running" or "stopped")
            increment_boot_count: Whether to increment boot counter

        Returns:
            Updated NodeState
        """
        try:
            # Get current state
            state_value, _ = self.client.get(self._get_state_key(node_id))
            if state_value:
                state_dict = json.loads(state_value.decode("utf-8"))
                state = NodeState(**state_dict)
            else:
                state = NodeState(
                    power_state="stopped",
                    last_state_change=datetime.utcnow().isoformat(),
                    boot_count=0,
                )

            # Update state
            state.power_state = new_power_state
            state.last_state_change = datetime.utcnow().isoformat()
            if increment_boot_count:
                state.boot_count += 1

            # Save updated state
            self.client.put(
                self._get_state_key(node_id),
                json.dumps(state.dict()).encode("utf-8"),
            )

            print(f"[NodeService] Updated node {node_id} state to {new_power_state}")
            return state
        except Exception as e:
            print(f"[NodeService] Error updating node {node_id} state: {e}")
            raise HTTPException(
                status_code=500, detail=f"Failed to update node {node_id} state"
            )

    def list_nodes(self) -> List[str]:
        """List all registered node IDs from etcd.

        Returns:
            Sorted list of node IDs
        """
        try:
            node_ids = set()
            for value, metadata in self.client.get_prefix(self.prefix):
                # Extract node_id from key path: /greenscale/nodes/{node_id}/...
                key = metadata.key.decode("utf-8")
                parts = key.split("/")
                if len(parts) >= 4:
                    node_id = parts[3]
                    node_ids.add(node_id)

            return sorted(list(node_ids))
        except Exception as e:
            print(f"[NodeService] Error listing nodes: {e}")
            return []

    def delete_node(self, node_id: str):
        """Delete all data for a node from etcd.

        Args:
            node_id: Node identifier

        Raises:
            HTTPException: If node not found
        """
        # Check if node exists
        if not self.get_node(node_id):
            raise HTTPException(status_code=404, detail=f"Node {node_id} not found")

        try:
            # Delete all keys for this node
            self.client.delete_prefix(f"{self.prefix}/{node_id}")
            print(f"[NodeService] Deleted node: {node_id}")
        except Exception as e:
            print(f"[NodeService] Error deleting node {node_id}: {e}")
            raise HTTPException(
                status_code=500, detail=f"Failed to delete node {node_id}"
            )

    def get_node_stats(self) -> dict:
        """Get statistics about registered nodes.

        Returns:
            Dictionary with total, running, and stopped node counts
        """
        node_ids = self.list_nodes()
        total = len(node_ids)
        running = 0
        stopped = 0

        for node_id in node_ids:
            node_info = self.get_node(node_id)
            if node_info:
                if node_info.state.power_state == "running":
                    running += 1
                elif node_info.state.power_state == "stopped":
                    stopped += 1

        return {"total": total, "running": running, "stopped": stopped}

    def power_on_node(self, node_id: str) -> Tuple[bool, str]:
        """Power on a node via vmEngine.

        Args:
            node_id: Node identifier

        Returns:
            Tuple of (success: bool, message: str)
        """
        node_info = self.get_node(node_id)
        if not node_info:
            raise HTTPException(status_code=404, detail=f"Node {node_id} not found")

        # Check if already running
        if node_info.state.power_state == "running":
            return True, f"Node {node_id} is already running"

        # Get VM name from metadata
        vm_name = node_info.metadata.multipass_vm_name
        if not vm_name:
            raise HTTPException(
                status_code=400,
                detail=f"Node {node_id} has no multipass_vm_name configured"
            )

        try:
            # Call vmEngine to start the VM
            vmengine = get_vmengine_client()
            success, message = vmengine.start_vm(vm_name)

            if success:
                # Update state to running
                self.update_state(node_id, "running", increment_boot_count=True)
                logging.info(f"Node {node_id} (VM: {vm_name}) powered on successfully")
                return True, f"VM {vm_name} started successfully"
            else:
                # vmEngine failed - check if VM is actually already running (fallback)
                logging.warning(f"vmEngine failed to start {vm_name}: {message}")
                logging.info(f"Checking if VM {vm_name} is already running via multipass fallback...")

                try:
                    import subprocess
                    result = subprocess.run(
                        ["multipass", "info", vm_name],
                        capture_output=True,
                        text=True,
                        timeout=5
                    )
                    if result.returncode == 0 and "Running" in result.stdout:
                        logging.info(f"VM {vm_name} is already running - updating state in etcd")
                        self.update_state(node_id, "running", increment_boot_count=False)
                        return True, f"VM {vm_name} is already running (vmEngine unreachable, used multipass fallback)"
                except Exception as fallback_err:
                    logging.warning(f"Multipass fallback check failed: {fallback_err}")

                logging.error(f"Failed to power on node {node_id}: {message}")
                return False, f"Failed to start VM {vm_name}: {message}"

        except Exception as e:
            logging.error(f"Error powering on node {node_id}: {e}")
            raise HTTPException(
                status_code=500,
                detail=f"Failed to power on node {node_id}: {str(e)}"
            )

    def power_off_node(self, node_id: str, force: bool = False) -> Tuple[bool, str]:
        """Power off a node via vmEngine.

        Args:
            node_id: Node identifier
            force: Whether to force shutdown

        Returns:
            Tuple of (success: bool, message: str)
        """
        node_info = self.get_node(node_id)
        if not node_info:
            raise HTTPException(status_code=404, detail=f"Node {node_id} not found")

        # Check if already stopped
        if node_info.state.power_state == "stopped":
            return True, f"Node {node_id} is already stopped"

        # Get VM name from metadata
        vm_name = node_info.metadata.multipass_vm_name
        if not vm_name:
            raise HTTPException(
                status_code=400,
                detail=f"Node {node_id} has no multipass_vm_name configured"
            )

        try:
            # Call vmEngine to stop the VM
            vmengine = get_vmengine_client()
            success, message = vmengine.stop_vm(vm_name, force=force)

            if success:
                # Update state to stopped
                self.update_state(node_id, "stopped")
                logging.info(f"Node {node_id} (VM: {vm_name}) powered off successfully")
                return True, f"VM {vm_name} stopped successfully"
            else:
                logging.error(f"Failed to power off node {node_id}: {message}")
                return False, f"Failed to stop VM {vm_name}: {message}"

        except Exception as e:
            logging.error(f"Error powering off node {node_id}: {e}")
            raise HTTPException(
                status_code=500,
                detail=f"Failed to power off node {node_id}: {str(e)}"
            )
