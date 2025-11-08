"""Power Management Service Integration for Consolidation Engine.

Integrates with the GreenScale Power Management Service to control node power states.
Uses the actual PMS REST API endpoints.
"""

import os
import requests
import logging
from typing import Optional


def _get_power_mgmt_url() -> str:
    """Get Power Management Service URL from environment."""
    return os.getenv(
        "POWER_MANAGEMENT_URL",
        "http://localhost:8000"  # Local dev. Use http://power-management-service.greenscale.svc.cluster.local:8000 for K8s
    )


def power_down_node(node_name: str, timeout: int = 10) -> bool:
    """Call Power Management Service to power down a node.
    
    Args:
        node_name: Name/ID of the node to power down
        timeout: Request timeout in seconds
        
    Returns:
        True if power-off was successful, False otherwise
    """
    try:
        power_mgmt_url = _get_power_mgmt_url()
        
        # Use correct PMS API endpoint: POST /nodes/{node_id}/power-off
        response = requests.post(
            f"{power_mgmt_url}/nodes/{node_name}/power-off",
            timeout=timeout
        )
        
        if response.status_code == 200:
            data = response.json()
            logging.info(
                f"Successfully powered off node {node_name}: "
                f"{data.get('message', 'OK')}"
            )
            return True
        elif response.status_code == 404:
            logging.error(f"Node {node_name} not found in Power Management Service")
            return False
        else:
            logging.error(
                f"Failed to power off {node_name}: "
                f"HTTP {response.status_code} - {response.text}"
            )
            return False
            
    except requests.Timeout:
        logging.error(f"Timeout calling Power Management Service for {node_name}")
        return False
    except requests.ConnectionError as e:
        logging.error(f"Cannot connect to Power Management Service: {e}")
        return False
    except Exception as e:
        logging.error(f"Error calling Power Management Service: {e}")
        return False


def power_up_node(node_name: str, timeout: int = 10) -> bool:
    """Call Power Management Service to power up a node.
    
    Args:
        node_name: Name/ID of the node to power up
        timeout: Request timeout in seconds
        
    Returns:
        True if power-on was successful, False otherwise
    """
    try:
        power_mgmt_url = _get_power_mgmt_url()
        
        # Use correct PMS API endpoint: POST /nodes/{node_id}/power-on
        response = requests.post(
            f"{power_mgmt_url}/nodes/{node_name}/power-on",
            timeout=timeout
        )
        
        if response.status_code == 200:
            data = response.json()
            logging.info(
                f"Successfully powered on node {node_name}: "
                f"{data.get('message', 'OK')}"
            )
            return True
        elif response.status_code == 404:
            logging.error(f"Node {node_name} not found in Power Management Service")
            return False
        else:
            logging.error(
                f"Failed to power on {node_name}: "
                f"HTTP {response.status_code} - {response.text}"
            )
            return False
            
    except requests.Timeout:
        logging.error(f"Timeout calling Power Management Service for {node_name}")
        return False
    except requests.ConnectionError as e:
        logging.error(f"Cannot connect to Power Management Service: {e}")
        return False
    except Exception as e:
        logging.error(f"Error powering up {node_name}: {e}")
        return False


def get_node_power_state(node_name: str, timeout: int = 5) -> Optional[str]:
    """Get current power state of a node.
    
    Args:
        node_name: Name/ID of the node
        timeout: Request timeout in seconds
        
    Returns:
        Power state ('running' or 'stopped'), or None if unavailable
    """
    try:
        power_mgmt_url = _get_power_mgmt_url()
        
        # Use PMS API endpoint: GET /nodes/{node_id}
        response = requests.get(
            f"{power_mgmt_url}/nodes/{node_name}",
            timeout=timeout
        )
        
        if response.status_code == 200:
            data = response.json()
            power_state = data.get('state', {}).get('power_state')
            logging.debug(f"Node {node_name} power state: {power_state}")
            return power_state
        elif response.status_code == 404:
            logging.warning(f"Node {node_name} not found in Power Management Service")
            return None
        else:
            logging.error(f"Failed to get power state for {node_name}: HTTP {response.status_code}")
            return None
            
    except Exception as e:
        logging.debug(f"Could not get power state for {node_name}: {e}")
        return None
