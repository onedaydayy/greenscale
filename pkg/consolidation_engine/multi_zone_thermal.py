# Multi-Zone Thermal Awareness Module
# Handles temperature monitoring and zone-aware consolidation

import logging
from typing import Dict, List, Tuple
import os
import json

# Zone configuration from environment
ZONE_MAPPING = json.loads(os.getenv("ZONE_MAPPING", '{"z0": "us-west", "z1": "us-east", "z2": "eu-central"}'))
ZONE_TEMP_THRESHOLDS = json.loads(os.getenv("ZONE_TEMP_THRESHOLDS", '{"z0": 28, "z1": 30, "z2": 26}'))

def get_zone_temperatures(signals_stub) -> Dict[str, float]:
    """Get temperature for all configured zones."""
    from signals_pb2 import ZoneRequest
    
    zone_temps = {}
    for zone_id in ZONE_MAPPING.keys():
        try:
            thermal_resp = signals_stub.GetThermalData(ZoneRequest(zone=zone_id))
            zone_temps[zone_id] = thermal_resp.temperature_c
            logging.info(f"Zone {zone_id} ({ZONE_MAPPING[zone_id]}): {thermal_resp.temperature_c}°C")
        except Exception as e:
            logging.warning(f"Failed to get temperature for zone {zone_id}: {e}")
            zone_temps[zone_id] = 25.0  # Default temperature
    
    return zone_temps

def analyze_thermal_zones(zone_temps: Dict[str, float]) -> Tuple[List[str], List[str]]:
    """
    Analyze zones by temperature and identify hot zones to evacuate
    and cool zones to consolidate into.
    
    Returns:
        hot_zones: List of zone IDs that are too hot
        cool_zones: List of zone IDs that are cool enough for consolidation
    """
    hot_zones = []
    cool_zones = []
    
    for zone_id, temp in zone_temps.items():
        threshold = ZONE_TEMP_THRESHOLDS.get(zone_id, 28)
        
        if temp > threshold:
            hot_zones.append(zone_id)
            logging.warning(f"Zone {zone_id} is HOT: {temp}°C > {threshold}°C threshold")
        elif temp < threshold - 5:  # Cool zone (5°C below threshold)
            cool_zones.append(zone_id)
            logging.info(f"Zone {zone_id} is COOL: {temp}°C (good for consolidation)")
    
    return hot_zones, cool_zones

def get_node_zone_mapping(nodes: List[str]) -> Dict[str, str]:
    """
    Map nodes to their zones based on node labels or naming convention.
    
    Example: 
    - k3s-master -> z0
    - k3s-agent1 -> z0
    - k3s-agent2 -> z1
    """
    node_zones = {}
    
    # Simple mapping based on node name patterns
    # In production, this would query Kubernetes node labels
    for node in nodes:
        if "master" in node.lower() or "agent1" in node.lower():
            node_zones[node] = "z0"
        elif "agent2" in node.lower():
            node_zones[node] = "z1"
        else:
            # Default zone
            node_zones[node] = "z0"
    
    return node_zones

def zone_aware_consolidation(
    nodes_to_consolidate: List[str],
    target_nodes: List[str],
    zone_temps: Dict[str, float]
) -> Tuple[List[str], List[str]]:
    """
    Adjust consolidation plan based on zone temperatures.
    Avoid consolidating TO hot zones, prefer cool zones.
    """
    node_zones = get_node_zone_mapping(nodes_to_consolidate + target_nodes)
    hot_zones, cool_zones = analyze_thermal_zones(zone_temps)
    
    # Filter out target nodes in hot zones
    safe_targets = []
    for node in target_nodes:
        node_zone = node_zones.get(node, "z0")
        if node_zone not in hot_zones:
            safe_targets.append(node)
        else:
            logging.warning(f"Excluding {node} from targets (in hot zone {node_zone})")
    
    # Prioritize nodes in hot zones for consolidation (evacuate them)
    priority_consolidate = []
    normal_consolidate = []
    
    for node in nodes_to_consolidate:
        node_zone = node_zones.get(node, "z0")
        if node_zone in hot_zones:
            priority_consolidate.append(node)
            logging.info(f"Priority consolidation for {node} (in hot zone {node_zone})")
        else:
            normal_consolidate.append(node)
    
    # Combine with priority first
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
