#!/usr/bin/env python3
"""Initialize customer nodes in the Power Management Service for GreenScale.

This script registers customer-specific k3s cluster nodes with the Power Management Service.
Customer nodes are dedicated to customer workloads and can be independently managed for
energy efficiency and sustainability.

Usage:
    python init_customer_nodes.py [--pms-url URL] [--clear-existing]

Example:
    python init_customer_nodes.py --pms-url http://localhost:8080
    python init_customer_nodes.py --pms-url http://localhost:8080 --clear-existing --verbose
"""
import argparse
import logging
import sys
import time
from typing import Optional

import requests
from requests.exceptions import RequestException


# Customer node configurations
# These nodes are optimized for customer workloads with varying characteristics
CUSTOMER_NODES = [
    {
        "node_id": "customer-node-1",
        "multipass_vm_name": "customer-node-1",
        "ipmi_address": None,
        "zone": "zone-customer-a",
        "location": "FR",  # France - low carbon intensity (~60 gCO2/kWh, nuclear power)
        "hvac_zone": "datacenter-D-row-1",  # Cool zone (~22°C)
        "hardware": {
            "cpu_cores": 6,
            "memory_gb": 12,
            "disk_gb": 80,
            "power_draw_watts": 180,
            "boot_time_seconds": 35,
        },
    },
    {
        "node_id": "customer-node-2",
        "multipass_vm_name": "customer-node-2",
        "ipmi_address": None,
        "zone": "zone-customer-b",
        "location": "NO",  # Norway - very low carbon intensity (~20 gCO2/kWh, hydro power)
        "hvac_zone": "datacenter-D-row-2",  # Cool zone (~21°C)
        "hardware": {
            "cpu_cores": 8,
            "memory_gb": 16,
            "disk_gb": 100,
            "power_draw_watts": 220,
            "boot_time_seconds": 40,
        },
    },
    {
        "node_id": "customer-node-3",
        "multipass_vm_name": "customer-node-3",
        "ipmi_address": None,
        "zone": "zone-customer-c",
        "location": "AU",  # Australia - higher carbon intensity (~700 gCO2/kWh, coal)
        "hvac_zone": "datacenter-D-row-3",  # Warmer zone (~26°C)
        "hardware": {
            "cpu_cores": 4,
            "memory_gb": 8,
            "disk_gb": 60,
            "power_draw_watts": 140,
            "boot_time_seconds": 30,
        },
    },
]


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Initialize customer nodes in Power Management Service"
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
        help="Clear existing customer nodes before initializing",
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
    """Check if PMS is healthy and reachable."""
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
    """List all registered nodes."""
    try:
        response = requests.get(f"{base_url}/nodes", timeout=timeout)
        response.raise_for_status()
        return response.json()
    except RequestException as e:
        logging.error(f"Failed to list nodes: {e}")
        return []


def delete_node(base_url: str, node_id: str, timeout: int) -> bool:
    """Delete a node from PMS."""
    try:
        response = requests.delete(f"{base_url}/nodes/{node_id}", timeout=timeout)
        response.raise_for_status()
        return True
    except RequestException as e:
        logging.warning(f"Failed to delete node {node_id}: {e}")
        return False


def register_node(base_url: str, node_config: dict, timeout: int) -> Optional[dict]:
    """Register a node with PMS."""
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


def clear_customer_nodes(base_url: str, timeout: int):
    """Clear existing customer nodes from PMS."""
    nodes = list_nodes(base_url, timeout)
    customer_nodes = [n for n in nodes if n.get("node_id", "").startswith("customer-")]

    if not customer_nodes:
        logging.info("No existing customer nodes to clear")
        return

    logging.info(f"Clearing {len(customer_nodes)} existing customer nodes...")
    for node in customer_nodes:
        node_id = node.get("node_id")
        if delete_node(base_url, node_id, timeout):
            logging.info(f"  ✓ Deleted node: {node_id}")
        else:
            logging.warning(f"  ✗ Failed to delete node: {node_id}")

    time.sleep(1)


def initialize_nodes(base_url: str, nodes: list[dict], timeout: int):
    """Initialize customer nodes in PMS."""
    logging.info(f"Initializing {len(nodes)} customer nodes...")

    success_count = 0
    for node_config in nodes:
        node_id = node_config["node_id"]
        hw = node_config["hardware"]

        result = register_node(base_url, node_config, timeout)
        if result:
            logging.info(
                f"  ✓ Registered node: {node_id} "
                f"({hw['cpu_cores']} cores, {hw['memory_gb']} GB RAM, "
                f"{hw['power_draw_watts']}W, zone: {node_config['hvac_zone']}, "
                f"location: {node_config['location']})"
            )
            success_count += 1
        else:
            logging.error(f"  ✗ Failed to register node: {node_id}")

    logging.info(f"Successfully registered {success_count}/{len(nodes)} customer nodes")


def verify_nodes(base_url: str, timeout: int):
    """Verify that customer nodes were registered successfully."""
    logging.info("Verifying registered customer nodes...")
    all_nodes = list_nodes(base_url, timeout)
    customer_nodes = [n for n in all_nodes if n.get("node_id", "").startswith("customer-")]

    if not customer_nodes:
        logging.warning("No customer nodes found in PMS!")
        return

    logging.info(f"Found {len(customer_nodes)} registered customer nodes:")
    for node in customer_nodes:
        node_id = node.get("node_id")
        metadata = node.get("metadata", {})
        state = node.get("state", {})
        hw = metadata.get("hardware", {})

        logging.info(
            f"  ✓ {node_id}: "
            f"{hw.get('cpu_cores')}C/{hw.get('memory_gb')}GB, "
            f"{hw.get('power_draw_watts')}W, "
            f"state: {state.get('power_state', 'unknown')}, "
            f"location: {metadata.get('location', 'N/A')}, "
            f"hvac_zone: {metadata.get('hvac_zone', 'N/A')}"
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

        # Clear existing customer nodes if requested
        if args.clear_existing:
            clear_customer_nodes(args.pms_url, args.timeout)

        # Initialize customer nodes
        initialize_nodes(args.pms_url, CUSTOMER_NODES, args.timeout)

        # Verify nodes were registered
        verify_nodes(args.pms_url, args.timeout)

        logging.info("✓ Customer node initialization complete!")
        return 0

    except KeyboardInterrupt:
        logging.warning("\n✗ Initialization interrupted by user")
        return 130
    except Exception as e:
        logging.error(f"✗ Customer node initialization failed: {e}")
        if args.verbose:
            import traceback
            traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
