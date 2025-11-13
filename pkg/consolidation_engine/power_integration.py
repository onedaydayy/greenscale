"""Power Management Service integration for node power control.

This module provides a production-ready client for the Power Management Service REST API,
including:
- Node power on/off operations
- Node metadata queries (hardware specs, power state)
- Real energy consumption calculations based on actual node specifications
"""

import os
import logging
from typing import Optional, Dict, List, Tuple

import requests
from requests.exceptions import RequestException

from metrics import POWER_ACTIONS, NODES_QUERIED
from integrations import get_power_management_base_url


# ============================================================================
# NODE METADATA QUERIES
# ============================================================================

def get_node_info(node_name: str) -> Optional[Dict]:
    """Query full node metadata and state from Power Management Service.

    Args:
        node_name: Node identifier

    Returns:
        Node information dictionary with structure:
        {
            'node_id': str,
            'metadata': {
                'hardware': {
                    'cpu_cores': int,
                    'memory_gb': int,
                    'disk_gb': int,
                    'power_draw_watts': int,
                    'boot_time_seconds': int
                },
                'zone': str,
                'location': str,
                'hvac_zone': str,
                ...
            },
            'state': {
                'power_state': str,  # 'running' or 'stopped'
                'last_state_change': str,
                'boot_count': int
            }
        }
        Returns None if node not found or query fails
    """
    try:
        base_url = get_power_management_base_url()
        response = requests.get(
            f"{base_url}/nodes/{node_name}",
            timeout=10
        )

        # Handle 404 Not Found gracefully
        if response.status_code == 404:
            logging.warning(f"Node {node_name} not found in Power Management Service")
            NODES_QUERIED.labels(source="power_management").inc()
            return None

        response.raise_for_status()
        node_info = response.json()

        NODES_QUERIED.labels(source="power_management").inc()
        logging.debug(f"Retrieved metadata for node {node_name}")
        return node_info

    except RequestException as e:
        logging.error(f"Failed to query node {node_name} metadata: {e}")
        NODES_QUERIED.labels(source="power_management").inc()
        return None


def get_all_nodes() -> List[Dict]:
    """Query all registered nodes from Power Management Service.

    Returns:
        List of node information dictionaries (same structure as get_node_info)
        Empty list if query fails
    """
    try:
        base_url = get_power_management_base_url()
        response = requests.get(
            f"{base_url}/nodes",
            timeout=10
        )
        response.raise_for_status()
        nodes = response.json()

        logging.info(f"Retrieved {len(nodes)} nodes from Power Management Service")
        return nodes

    except RequestException as e:
        logging.error(f"Failed to list all nodes: {e}")
        return []


def get_node_power_watts(node_name: str) -> Optional[int]:
    """Get the power draw in watts for a specific node.

    Args:
        node_name: Node identifier

    Returns:
        Power draw in watts, or None if node not found or query fails
    """
    node_info = get_node_info(node_name)
    if not node_info:
        return None

    try:
        power_watts = node_info['metadata']['hardware']['power_draw_watts']
        logging.debug(f"Node {node_name} power draw: {power_watts}W")
        return power_watts
    except (KeyError, TypeError) as e:
        logging.error(f"Failed to extract power_draw_watts for {node_name}: {e}")
        return None


# ============================================================================
# POWER CONTROL OPERATIONS
# ============================================================================

def power_down_node(node_name: str) -> bool:
    """Power down a node via Power Management Service.

    This calls the PMS REST API to initiate node shutdown, which in turn
    communicates with vmEngine to stop the underlying VM.

    Args:
        node_name: Node identifier

    Returns:
        True if power-down initiated successfully, False otherwise
    """
    try:
        base_url = get_power_management_base_url()
        response = requests.post(
            f"{base_url}/nodes/{node_name}/power-off",
            timeout=30  # Longer timeout for power operations
        )

        # Handle 404 Not Found
        if response.status_code == 404:
            logging.error(f"Cannot power down {node_name}: Node not found in PMS")
            POWER_ACTIONS.labels(node=node_name, action="power_off", status="not_found").inc()
            return False

        response.raise_for_status()
        result = response.json()

        logging.info(
            f"Powered off node {node_name}: {result.get('message', 'success')} "
            f"(shutdown time: {result.get('simulated_delay_seconds', 0)}s)"
        )
        POWER_ACTIONS.labels(node=node_name, action="power_off", status="success").inc()
        return True

    except RequestException as e:
        logging.error(f"Failed to power down {node_name}: {e}")
        POWER_ACTIONS.labels(node=node_name, action="power_off", status="error").inc()
        return False


def power_up_node(node_name: str) -> bool:
    """Power up a node via Power Management Service.

    This calls the PMS REST API to initiate node startup, which in turn
    communicates with vmEngine to start the underlying VM.

    Args:
        node_name: Node identifier

    Returns:
        True if power-on initiated successfully, False otherwise
    """
    try:
        base_url = get_power_management_base_url()
        response = requests.post(
            f"{base_url}/nodes/{node_name}/power-on",
            timeout=60  # Longer timeout for boot operations
        )

        # Handle 404 Not Found
        if response.status_code == 404:
            logging.error(f"Cannot power on {node_name}: Node not found in PMS")
            POWER_ACTIONS.labels(node=node_name, action="power_on", status="not_found").inc()
            return False

        response.raise_for_status()
        result = response.json()

        logging.info(
            f"Powered on node {node_name}: {result.get('message', 'success')} "
            f"(boot time: {result.get('simulated_delay_seconds', 0)}s)"
        )
        POWER_ACTIONS.labels(node=node_name, action="power_on", status="success").inc()
        return True

    except RequestException as e:
        logging.error(f"Failed to power on {node_name}: {e}")
        POWER_ACTIONS.labels(node=node_name, action="power_on", status="error").inc()
        return False


# ============================================================================
# ENERGY CALCULATION
# ============================================================================

def calculate_energy_savings(node_ids: List[str]) -> Tuple[float, float]:
    """Calculate energy and cost savings from powering down nodes.

    This function queries actual hardware specifications from the Power Management Service
    to calculate real energy savings based on each node's power_draw_watts.

    Args:
        node_ids: List of node identifiers that were powered down

    Returns:
        Tuple of (energy_saved_kwh, cost_saved_usd)
    """
    if not node_ids:
        return 0.0, 0.0

    total_power_watts = 0
    successful_queries = 0
    fallback_watts = int(os.getenv("ENERGY_CALCULATION_FALLBACK_WATTS", "400"))

    # Query actual power draw for each node
    for node_id in node_ids:
        power_watts = get_node_power_watts(node_id)

        if power_watts:
            total_power_watts += power_watts
            successful_queries += 1
            logging.debug(f"Node {node_id}: {power_watts}W")
        else:
            # Fallback to configured default if query fails
            logging.warning(
                f"Could not query power for {node_id}, using fallback: {fallback_watts}W"
            )
            total_power_watts += fallback_watts

    # Calculate hourly energy savings (convert W to kW)
    energy_saved_kwh = total_power_watts / 1000.0

    # Calculate cost savings
    energy_cost_per_kwh = float(os.getenv("ENERGY_COST_PER_KWH", "0.12"))
    energy_cost_saved = energy_saved_kwh * energy_cost_per_kwh

    # Calculate carbon savings and credit value
    carbon_per_kwh = float(os.getenv("CURRENT_CARBON_INTENSITY", "250"))  # gCO2/kWh
    carbon_credit_price = float(os.getenv("CARBON_CREDIT_PER_TON", "50"))  # USD/ton

    carbon_saved_g = energy_saved_kwh * carbon_per_kwh
    carbon_saved_tons = carbon_saved_g / 1_000_000  # Convert g to tons
    carbon_credit_value = carbon_saved_tons * carbon_credit_price

    total_cost_saved = energy_cost_saved + carbon_credit_value

    logging.info(
        f"Energy savings from {len(node_ids)} nodes: "
        f"{energy_saved_kwh:.2f} kWh/hr "
        f"({successful_queries}/{len(node_ids)} nodes queried successfully)"
    )
    logging.info(
        f"Cost savings: ${total_cost_saved:.2f}/hr "
        f"(energy: ${energy_cost_saved:.2f}, carbon credits: ${carbon_credit_value:.2f})"
    )

    return energy_saved_kwh, total_cost_saved
