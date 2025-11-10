# Power Management Service Integration
# Add this to your consolidation engine

import requests
import logging

def power_down_node(node_name: str) -> bool:
    """Call Power Management Service to power down a node."""
    try:
        power_mgmt_url = "http://power-management-service.greenscale.svc.cluster.local:8000"
        response = requests.post(
            f"{power_mgmt_url}/nodes/{node_name}/power-off",
            timeout=30
        )
        if response.status_code == 200:
            logging.info(f"Successfully initiated shutdown for node {node_name}")
            return True
        else:
            logging.error(f"Failed to shutdown {node_name}: {response.status_code}")
            return False
    except Exception as e:
        logging.error(f"Error calling Power Management Service: {e}")
        return False

def power_up_node(node_name: str) -> bool:
    """Call Power Management Service to power up a node."""
    try:
        power_mgmt_url = "http://power-management-service.greenscale.svc.cluster.local:8000"
        response = requests.post(
            f"{power_mgmt_url}/nodes/{node_name}/power-on",
            timeout=120
        )
        if response.status_code == 200:
            logging.info(f"Successfully initiated power-on for node {node_name}")
            return True
        else:
            logging.error(f"Failed to power-on {node_name}: {response.status_code}")
            return False
    except Exception as e:
        logging.error(f"Error powering up {node_name}: {e}")
        return False

def get_node_power_state(node_name: str) -> dict:
    """Query the power state of a node from Power Management Service."""
    try:
        power_mgmt_url = "http://power-management-service.greenscale.svc.cluster.local:8000"
        response = requests.get(
            f"{power_mgmt_url}/nodes/{node_name}"
        )
        if response.status_code == 200:
            return response.json()
        else:
            logging.error(f"Failed to get power state for {node_name}: {response.status_code}")
            return None
    except Exception as e:
        logging.error(f"Error querying power state for {node_name}: {e}")
        return None
