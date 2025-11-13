# Multi-Zone Thermal Awareness Module
# Handles temperature monitoring and zone-aware consolidation
# Integrates with Power Management Service for real node-to-zone mappings

import logging
from typing import Dict, List, Tuple, Optional
import os
import json

# Temperature thresholds for determining hot zones (in Celsius)
DEFAULT_HOT_THRESHOLD = float(os.getenv("HOT_ZONE_THRESHOLD", "25.0"))
COOL_ZONE_MARGIN = float(os.getenv("COOL_ZONE_MARGIN", "5.0"))

def get_zone_temperatures(signals_stub, zone_ids: List[str]) -> Dict[str, float]:
    """Get temperature for specified HVAC zones.

    Args:
        signals_stub: gRPC stub for sustainability signals service
        zone_ids: List of HVAC zone identifiers to query

    Returns:
        Dictionary mapping zone_id to temperature in Celsius
    """
    from signals_pb2 import ZoneRequest

    zone_temps = {}
    for zone_id in zone_ids:
        try:
            thermal_resp = signals_stub.GetThermalData(ZoneRequest(zone=zone_id))
            zone_temps[zone_id] = thermal_resp.temperature_c
            logging.info(f"Zone {zone_id}: {thermal_resp.temperature_c}°C")
        except Exception as e:
            logging.warning(f"Failed to get temperature for zone {zone_id}: {e}")
            zone_temps[zone_id] = 22.0  # Default fallback temperature

    return zone_temps

def analyze_thermal_zones(zone_temps: Dict[str, float]) -> Tuple[List[str], List[str]]:
    """Analyze zones by temperature and identify hot/cool zones.

    Zones are classified based on temperature:
    - Hot zones: Temperature > HOT_ZONE_THRESHOLD (default 25°C) - should evacuate workloads
    - Cool zones: Temperature < (HOT_ZONE_THRESHOLD - COOL_ZONE_MARGIN) - good for consolidation

    Args:
        zone_temps: Dictionary mapping zone_id to temperature in Celsius

    Returns:
        Tuple of (hot_zones, cool_zones) as lists of zone IDs
    """
    hot_zones = []
    cool_zones = []

    for zone_id, temp in zone_temps.items():
        if temp > DEFAULT_HOT_THRESHOLD:
            hot_zones.append(zone_id)
            logging.warning(f"Zone {zone_id} is HOT: {temp}°C > {DEFAULT_HOT_THRESHOLD}°C threshold")
        elif temp < (DEFAULT_HOT_THRESHOLD - COOL_ZONE_MARGIN):
            cool_zones.append(zone_id)
            logging.info(f"Zone {zone_id} is COOL: {temp}°C (good for consolidation)")

    return hot_zones, cool_zones

def get_node_zone_mapping(nodes: List[str]) -> Dict[str, str]:
    """Query real node-to-HVAC-zone mappings from Power Management Service.

    This function queries the PMS API to get the actual hvac_zone assignment
    for each node, using the registered metadata.

    Args:
        nodes: List of node identifiers

    Returns:
        Dictionary mapping node_id to hvac_zone (e.g., 'k3s-master' -> 'hvac-zone-1')
        Nodes without zone assignments will not be included in the result
    """
    from power_integration import get_node_info

    node_zones = {}

    for node in nodes:
        node_info = get_node_info(node)

        if node_info:
            try:
                hvac_zone = node_info['metadata']['hvac_zone']
                node_zones[node] = hvac_zone
                logging.info(f"Node {node} -> HVAC zone {hvac_zone}")
            except (KeyError, TypeError) as e:
                logging.warning(f"Node {node} has no hvac_zone in metadata: {e}")
        else:
            logging.warning(f"Could not query metadata for node {node}")

    return node_zones

def get_zones_from_nodes(nodes: List[str]) -> List[str]:
    """Discover unique HVAC zones from a list of nodes.

    Queries PMS for each node's hvac_zone and returns deduplicated list.

    Args:
        nodes: List of node identifiers

    Returns:
        List of unique HVAC zone IDs
    """
    node_zones = get_node_zone_mapping(nodes)
    unique_zones = list(set(node_zones.values()))
    logging.info(f"Discovered {len(unique_zones)} unique HVAC zones from {len(nodes)} nodes")
    return unique_zones


def zone_aware_consolidation(
    nodes_to_consolidate: List[str],
    target_nodes: List[str],
    zone_temps: Dict[str, float]
) -> Tuple[List[str], List[str]]:
    """Adjust consolidation plan based on zone temperatures.

    Strategy:
    1. Query real node-to-zone mappings from PMS
    2. Identify hot zones (should be evacuated)
    3. Exclude target nodes in hot zones (don't consolidate TO hot zones)
    4. Prioritize consolidating FROM hot zones (evacuate overheating areas first)

    Args:
        nodes_to_consolidate: List of nodes identified for consolidation
        target_nodes: List of potential target nodes for workload placement
        zone_temps: Dictionary mapping zone_id to temperature in Celsius

    Returns:
        Tuple of (adjusted_nodes_to_consolidate, safe_target_nodes)
    """
    # Query real node-to-zone mappings from PMS
    all_nodes = nodes_to_consolidate + target_nodes
    node_zones = get_node_zone_mapping(all_nodes)

    # Analyze which zones are hot/cool
    hot_zones, cool_zones = analyze_thermal_zones(zone_temps)

    # Filter out target nodes in hot zones
    safe_targets = []
    for node in target_nodes:
        node_zone = node_zones.get(node)
        if not node_zone:
            # No zone mapping found, exclude from targets to be safe
            logging.warning(f"Excluding {node} from targets (no zone mapping)")
            continue

        if node_zone not in hot_zones:
            safe_targets.append(node)
        else:
            logging.warning(f"Excluding {node} from targets (in hot zone {node_zone})")

    # Prioritize nodes in hot zones for consolidation (evacuate them first)
    priority_consolidate = []
    normal_consolidate = []

    for node in nodes_to_consolidate:
        node_zone = node_zones.get(node)
        if not node_zone:
            # No zone mapping, keep in normal priority
            normal_consolidate.append(node)
            continue

        if node_zone in hot_zones:
            priority_consolidate.append(node)
            logging.info(f"Priority consolidation for {node} (in hot zone {node_zone})")
        else:
            normal_consolidate.append(node)

    # Combine with priority first (evacuate hot zones before normal consolidation)
    final_consolidate = priority_consolidate + normal_consolidate

    return final_consolidate, safe_targets

def calculate_thermal_efficiency(zone_temps: Dict[str, float]) -> float:
    """
    Calculate overall thermal efficiency score (0-1).
    Lower temperatures = higher efficiency.
    """
    if not zone_temps:
        return 1.0
    
    avg_temp = sum(zone_temps.values()) / len(zone_temps)
    optimal_temp = 20.0  # Optimal datacenter temperature
    max_temp = 35.0  # Maximum before critical
    
    if avg_temp <= optimal_temp:
        return 1.0
    elif avg_temp >= max_temp:
        return 0.0
    else:
        # Linear decrease from optimal to max
        efficiency = 1.0 - ((avg_temp - optimal_temp) / (max_temp - optimal_temp))
        return max(0.0, min(1.0, efficiency))

def get_zone_recommendations(zone_temps: Dict[str, float]) -> List[str]:
    """Generate recommendations based on zone temperatures."""
    recommendations = []
    hot_zones, cool_zones = analyze_thermal_zones(zone_temps)
    
    if hot_zones:
        recommendations.append(f"⚠️ Hot zones detected: {', '.join(hot_zones)} - Evacuating workloads")
    
    if cool_zones:
        recommendations.append(f"✅ Cool zones available: {', '.join(cool_zones)} - Ideal for consolidation")
    
    efficiency = calculate_thermal_efficiency(zone_temps)
    if efficiency < 0.5:
        recommendations.append(f"🔥 Low thermal efficiency ({efficiency:.0%}) - Consider cooling optimization")
    elif efficiency > 0.8:
        recommendations.append(f"❄️ Excellent thermal efficiency ({efficiency:.0%})")
    
    return recommendations
