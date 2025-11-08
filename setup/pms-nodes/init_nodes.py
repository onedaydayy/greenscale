#!/usr/bin/env python3
"""Initialize nodes in the Power Management Service for GreenScale.

This script registers k3s cluster nodes with the Power Management Service,
including hardware specifications, zone assignments, and HVAC zone mappings.
It uses the PMS REST API to populate the initial node inventory.

Usage:
    python init_nodes.py [--pms-url URL] [--clear-existing]

Example:
    python init_nodes.py --pms-url http://localhost:8080
    python init_nodes.py --pms-url http://localhost:8080 --clear-existing --verbose
"""
import argparse
import logging
import sys
import time
from typing import Optional

import requests
from requests.exceptions import RequestException


# Sample node configurations based on SETUP.md cluster specs
# Updated with different locations and HVAC zones for sustainability signals testing
SAMPLE_NODES = [
    {
        "node_id": "k3s-master",
        "multipass_vm_name": "k3s-master",
        "ipmi_address": None,  # Mock deployment, no real IPMI
        "zone": "zone-master",
        "location": "SG",  # Singapore for carbon intensity
        "hvac_zone": "datacenter-C-row-1",  # Hot zone for testing
        "hardware": {
            "cpu_cores": 2,
            "memory_gb": 2,
            "disk_gb": 20,
            "power_draw_watts": 50,  # Control plane, moderate power
            "boot_time_seconds": 30,
        },
    },
    {
        "node_id": "k3s-agent1",
        "multipass_vm_name": "k3s-agent1",
        "ipmi_address": None,
        "zone": "zone-a",
        "location": "US",  # US - higher carbon intensity (~408 gCO2/kWh)
        "hvac_zone": "datacenter-A-row-1",  # Cool zone (~20°C)
        "hardware": {
            "cpu_cores": 4,
            "memory_gb": 8,
            "disk_gb": 50,
            "power_draw_watts": 150,  # More powerful than original
            "boot_time_seconds": 30,
        },
    },
    {
        "node_id": "k3s-agent2",
        "multipass_vm_name": "k3s-agent2",
        "ipmi_address": None,
        "zone": "zone-b",
        "location": "GB",  # UK - lower carbon intensity (~272 gCO2/kWh)
        "hvac_zone": "datacenter-B-row-2",  # Warm zone (~24°C)
        "hardware": {
            "cpu_cores": 4,
            "memory_gb": 8,
            "disk_gb": 50,
            "power_draw_watts": 120,  # More efficient than agent1
            "boot_time_seconds": 25,
        },
    },
]


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Initialize nodes in Power Management Service"
    )
    parser.add_argument(
        "--pms-url",
        type=str,
        default="http://localhost:8080",
        help="Power Management Service URL (default: http://localhost:8080)",
    )
    parser.add_argument(
        "--clear-existing",
        action="store_true",
        help="Clear all existing nodes before initializing",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose logging",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=10,
        help="HTTP request timeout in seconds (default: 10)",
    )
    return parser.parse_args()


def check_pms_health(base_url: str, timeout: int) -> bool:
    """Check if PMS is healthy and reachable.

    Args:
        base_url: Base URL of the PMS API
        timeout: Request timeout in seconds

    Returns:
        True if service is healthy, False otherwise
    """
    try:
        response = requests.get(f"{base_url}/health", timeout=timeout)
        response.raise_for_status()
        health = response.json()

        if health.get("status") == "healthy" and health.get("etcd") == "connected":
            logging.info(f"✓ PMS is healthy (etcd: {health.get('etcd')})")
            return True
        else:
            logging.error(f"PMS health check failed: {health}")
            return False
    except RequestException as e:
        logging.error(f"Failed to reach PMS at {base_url}: {e}")
        return False


def list_nodes(base_url: str, timeout: int) -> list[dict]:
    """List all registered nodes.

    Args:
        base_url: Base URL of the PMS API
        timeout: Request timeout in seconds

    Returns:
        List of node information dicts
    """
    try:
        response = requests.get(f"{base_url}/nodes", timeout=timeout)
        response.raise_for_status()
        return response.json()
    except RequestException as e:
        logging.error(f"Failed to list nodes: {e}")
        return []


def delete_node(base_url: str, node_id: str, timeout: int) -> bool:
    """Delete a node from PMS.

    Args:
        base_url: Base URL of the PMS API
        node_id: Node identifier to delete
        timeout: Request timeout in seconds

    Returns:
        True if deletion succeeded, False otherwise
    """
    try:
        response = requests.delete(f"{base_url}/nodes/{node_id}", timeout=timeout)
        response.raise_for_status()
        return True
    except RequestException as e:
        logging.warning(f"Failed to delete node {node_id}: {e}")
        return False


def register_node(base_url: str, node_config: dict, timeout: int) -> Optional[dict]:
    """Register a node with PMS.

    Args:
        base_url: Base URL of the PMS API
        node_config: Node configuration dict
        timeout: Request timeout in seconds

    Returns:
        Response data if successful, None otherwise
    """
    try:
        response = requests.post(
            f"{base_url}/nodes",
            json=node_config,
            timeout=timeout,
            headers={"Content-Type": "application/json"},
        )
        response.raise_for_status()
        return response.json()
    except RequestException as e:
        logging.error(f"Failed to register node {node_config['node_id']}: {e}")
        if hasattr(e, "response") and e.response is not None:
            try:
                error_detail = e.response.json()
                logging.error(f"  Error detail: {error_detail}")
            except Exception:
                logging.error(f"  Response: {e.response.text}")
        return None


def clear_all_nodes(base_url: str, timeout: int):
    """Clear all existing nodes from PMS.

    Args:
        base_url: Base URL of the PMS API
        timeout: Request timeout in seconds
    """
    nodes = list_nodes(base_url, timeout)
    if not nodes:
        logging.info("No existing nodes to clear")
        return

    logging.info(f"Clearing {len(nodes)} existing nodes...")
    for node in nodes:
        node_id = node.get("node_id")
        if delete_node(base_url, node_id, timeout):
            logging.info(f"  ✓ Deleted node: {node_id}")
        else:
            logging.warning(f"  ✗ Failed to delete node: {node_id}")

    # Brief pause to ensure deletions are processed
    time.sleep(1)


def initialize_nodes(base_url: str, nodes: list[dict], timeout: int):
    """Initialize nodes in PMS.

    Args:
        base_url: Base URL of the PMS API
        nodes: List of node configuration dicts
        timeout: Request timeout in seconds
    """
    logging.info(f"Initializing {len(nodes)} nodes...")

    success_count = 0
    for node_config in nodes:
        node_id = node_config["node_id"]
        hw = node_config["hardware"]

        result = register_node(base_url, node_config, timeout)
        if result:
            logging.info(
                f"  ✓ Registered node: {node_id} "
                f"({hw['cpu_cores']} cores, {hw['memory_gb']} GB RAM, "
                f"{hw['power_draw_watts']}W, zone: {node_config['hvac_zone']})"
            )
            success_count += 1
        else:
            logging.error(f"  ✗ Failed to register node: {node_id}")

    logging.info(f"Successfully registered {success_count}/{len(nodes)} nodes")


def verify_nodes(base_url: str, timeout: int):
    """Verify that nodes were registered successfully.

    Args:
        base_url: Base URL of the PMS API
        timeout: Request timeout in seconds
    """
    logging.info("Verifying registered nodes...")
    nodes = list_nodes(base_url, timeout)

    if not nodes:
        logging.warning("No nodes found in PMS!")
        return

    logging.info(f"Found {len(nodes)} registered nodes:")
    for node in nodes:
        node_id = node.get("node_id")
        metadata = node.get("metadata", {})
        state = node.get("state", {})
        hw = metadata.get("hardware", {})

        logging.info(
            f"  ✓ {node_id}: "
            f"{hw.get('cpu_cores')}C/{hw.get('memory_gb')}GB, "
            f"{hw.get('power_draw_watts')}W, "
            f"state: {state.get('power_state', 'unknown')}, "
            f"zone: {metadata.get('hvac_zone', 'N/A')}"
        )


def main():
    """Main entry point."""
    args = parse_args()

    # Configure logging
    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="[%(levelname)s] %(message)s",
    )

    try:
        # Check PMS health
        logging.info(f"Connecting to PMS at {args.pms_url}...")
        if not check_pms_health(args.pms_url, args.timeout):
            logging.error("PMS health check failed. Ensure the service is running and accessible.")
            return 1

        # Clear existing nodes if requested
        if args.clear_existing:
            clear_all_nodes(args.pms_url, args.timeout)

        # Initialize sample nodes
        initialize_nodes(args.pms_url, SAMPLE_NODES, args.timeout)

        # Verify nodes were registered
        verify_nodes(args.pms_url, args.timeout)

        logging.info("✓ Node initialization complete!")
        return 0

    except KeyboardInterrupt:
        logging.warning("\n✗ Initialization interrupted by user")
        return 130
    except Exception as e:
        logging.error(f"✗ Node initialization failed: {e}")
        if args.verbose:
            import traceback
            traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
