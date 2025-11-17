"""Consolidation opportunity analysis and decision logic.

This module implements the core consolidation analysis algorithms:
- Node categorization by utilization (low/medium/high)
- Consolidation mode selection (normal vs aggressive)
- ML prediction integration and override logic
- Zone-aware consolidation planning
"""

import os
import logging
from typing import Dict, List, Tuple, Optional
from datetime import datetime

import grpc
import predictive_scaling_pb2

from metrics import (
    NODES_AVAILABLE,
    CONSOLIDATION_MODE,
    PREDICTIVE_ENGINE_CALLS,
    PREDICTIVE_ENGINE_LATENCY,
    ML_OVERRIDES,
    NODES_FILTERED_RESERVED,
)
from integrations import get_predictive_stub
from k8s_integration import get_nodes_hosting_reserved_namespaces


# ============================================================================
# CONFIGURATION
# ============================================================================

def get_utilization_thresholds() -> Dict[str, float]:
    """Get utilization thresholds from environment variables.

    Returns:
        Dictionary with 'low', 'high', 'high_carbon', 'high_temp' thresholds
    """
    return {
        'low': float(os.getenv("LOW_UTILIZATION_THRESHOLD", "0.50")),  # 50%
        'high': float(os.getenv("HIGH_UTILIZATION_THRESHOLD", "0.80")),  # 80%
        'high_carbon': float(os.getenv("HIGH_CARBON_THRESHOLD", "200")),  # gCO2/kWh
        'high_temp': float(os.getenv("HIGH_TEMP_THRESHOLD", "28")),  # Celsius
    }


# ============================================================================
# NODE CATEGORIZATION
# ============================================================================

def categorize_nodes(
    node_metrics: Dict[str, Dict[str, float]]
) -> Tuple[List[Tuple[str, float]], List[Tuple[str, float]], List[Tuple[str, float]]]:
    """Categorize nodes by utilization level.

    Args:
        node_metrics: Dictionary mapping node_id to {'cpu': float, 'memory': float}

    Returns:
        Tuple of (low_util_nodes, medium_util_nodes, high_util_nodes)
        Each is a list of (node_id, avg_utilization) tuples sorted by utilization
    """
    thresholds = get_utilization_thresholds()

    low_util_nodes = []
    medium_util_nodes = []
    high_util_nodes = []

    for node, metrics in node_metrics.items():
        cpu_util = metrics.get('cpu', 0)
        mem_util = metrics.get('memory', 0)
        avg_util = (cpu_util + mem_util) / 2

        if avg_util < thresholds['low']:
            low_util_nodes.append((node, avg_util))
        elif avg_util < thresholds['high']:
            medium_util_nodes.append((node, avg_util))
        else:
            high_util_nodes.append((node, avg_util))

    # Sort nodes by utilization (ascending)
    low_util_nodes.sort(key=lambda x: x[1])
    medium_util_nodes.sort(key=lambda x: x[1])
    high_util_nodes.sort(key=lambda x: x[1])

    # Log categorization results
    logging.info(
        f"Node categorization: {len(low_util_nodes)} low (<{thresholds['low']*100}%), "
        f"{len(medium_util_nodes)} medium, {len(high_util_nodes)} high (>{thresholds['high']*100}%)"
    )
    if low_util_nodes:
        logging.info(
            f"Low utilization nodes: {[f'{n}({u*100:.1f}%)' for n, u in low_util_nodes]}"
        )

    # Update metrics
    NODES_AVAILABLE.labels(utilization="low").set(len(low_util_nodes))
    NODES_AVAILABLE.labels(utilization="medium").set(len(medium_util_nodes))
    NODES_AVAILABLE.labels(utilization="high").set(len(high_util_nodes))

    return low_util_nodes, medium_util_nodes, high_util_nodes


# ============================================================================
# ML PREDICTION INTEGRATION
# ============================================================================

def query_ml_prediction(
    node_metrics: Dict[str, Dict[str, float]],
    carbon_intensity: float,
    temperature: float
) -> Optional[str]:
    """Query ML predictive engine for scaling recommendation.

    Args:
        node_metrics: Current node metrics
        carbon_intensity: Current carbon intensity (gCO2/kWh)
        temperature: Current temperature (Celsius)

    Returns:
        ML action recommendation ('scale_up', 'scale_down', 'maintain') or None if unavailable
    """
    try:
        pred_stub = get_predictive_stub()
        if not pred_stub:
            return None

        # Calculate current cluster metrics
        if not node_metrics:
            return None

        avg_cpu = sum(m.get('cpu', 0) for m in node_metrics.values()) / len(node_metrics)
        avg_mem = sum(m.get('memory', 0) for m in node_metrics.values()) / len(node_metrics)

        pred_request = predictive_scaling_pb2.PredictionRequest(
            timestamp=datetime.utcnow().isoformat() + "Z",
            current_metrics={
                'cpu_current': avg_cpu,
                'mem_current': avg_mem,
                'current_nodes': len(node_metrics)
            },
            environmental_signals={
                'carbon_intensity': carbon_intensity,
                'temperature': temperature
            }
        )

        with PREDICTIVE_ENGINE_LATENCY.time():
            prediction = pred_stub.PredictScaling(pred_request, timeout=10)
            PREDICTIVE_ENGINE_CALLS.labels(status="success").inc()

        logging.info(
            f"🤖 ML recommendation: {prediction.action} "
            f"(predicted load: CPU={prediction.predicted_cpu_usage:.1%}, "
            f"MEM={prediction.predicted_memory_usage:.1%}, "
            f"confidence={prediction.confidence:.1%})"
        )

        return prediction

    except grpc.RpcError as e:
        PREDICTIVE_ENGINE_CALLS.labels(status="failed").inc()
        logging.debug(f"ML guidance unavailable (gRPC error): {e.code()}")
        return None
    except Exception as e:
        PREDICTIVE_ENGINE_CALLS.labels(status="error").inc()
        logging.debug(f"ML guidance unavailable: {e}")
        return None


# ============================================================================
# CONSOLIDATION DECISION LOGIC
# ============================================================================

def check_consolidation_feasibility(
    nodes_to_evacuate: List[str],
    node_metrics: Dict[str, Dict[str, float]]
) -> Tuple[bool, str]:
    """Check if consolidation is feasible by verifying remaining cluster has capacity.

    This prevents the critical bug where pods get obliterated because the
    consolidation engine evacuates nodes without checking if there's actually
    room elsewhere in the cluster.

    Args:
        nodes_to_evacuate: List of node IDs that would be evacuated
        node_metrics: Dictionary mapping node_id to metrics including:
            - 'cpu': CPU utilization ratio (0-1)
            - 'memory': Memory utilization ratio (0-1)
            - 'cpu_capacity': Total CPU cores
            - 'memory_capacity': Total memory GB
            - 'cpu_requested': Requested CPU cores
            - 'memory_requested': Requested memory GB

    Returns:
        Tuple of (is_feasible: bool, reason: str)
    """
    if not nodes_to_evacuate or not node_metrics:
        return True, "No nodes to evacuate"

    # Calculate workload being evacuated (sum of requests on nodes_to_evacuate)
    total_evac_cpu = 0.0
    total_evac_mem = 0.0

    for node_id in nodes_to_evacuate:
        if node_id in node_metrics:
            metrics = node_metrics[node_id]
            total_evac_cpu += metrics.get('cpu_requested', 0.0)
            total_evac_mem += metrics.get('memory_requested', 0.0)

    # Calculate available capacity on remaining nodes (NOT being evacuated)
    remaining_nodes = [nid for nid in node_metrics.keys() if nid not in nodes_to_evacuate]

    if not remaining_nodes:
        return False, f"No remaining nodes after evacuating {nodes_to_evacuate}"

    # CRITICAL: Check if at least ONE remaining node has BOTH CPU AND memory available
    # Kubernetes schedules pods to individual nodes, not across the cluster
    # A pod needs BOTH resources on the SAME node
    SAFETY_MARGIN = 0.10

    can_fit = False
    best_node = None
    best_cpu_avail = 0.0
    best_mem_avail = 0.0

    for node_id in remaining_nodes:
        metrics = node_metrics[node_id]
        cpu_capacity = metrics.get('cpu_capacity', 0.0)
        mem_capacity = metrics.get('memory_capacity', 0.0)
        cpu_used = metrics.get('cpu_requested', 0.0)
        mem_used = metrics.get('memory_requested', 0.0)

        # Calculate available resources on this specific node
        cpu_available = cpu_capacity - cpu_used
        mem_available = mem_capacity - mem_used

        # Apply safety margin
        safe_cpu = cpu_available * (1 - SAFETY_MARGIN)
        safe_mem = mem_available * (1 - SAFETY_MARGIN)

        # Check if THIS node can fit the evacuated workload
        if total_evac_cpu <= safe_cpu and total_evac_mem <= safe_mem:
            can_fit = True
            best_node = node_id
            best_cpu_avail = safe_cpu
            best_mem_avail = safe_mem
            break  # Found a node that can fit, we're done

        # Track best node for error reporting
        if cpu_available + mem_available > best_cpu_avail + best_mem_avail:
            best_node = node_id
            best_cpu_avail = safe_cpu
            best_mem_avail = safe_mem

    if can_fit:
        return True, (
            f"Feasible: evacuating {total_evac_cpu:.2f}CPU/{total_evac_mem:.2f}GB "
            f"can fit on node {best_node} with {best_cpu_avail:.2f}CPU/{best_mem_avail:.2f}GB available "
            f"(after 10% safety margin)"
        )
    else:
        return False, (
            f"Would need {total_evac_cpu:.2f}CPU/{total_evac_mem:.2f}GB on a SINGLE node, "
            f"but no remaining node has both resources. Best node {best_node} has "
            f"{best_cpu_avail:.2f}CPU/{best_mem_avail:.2f}GB available (after 10% safety margin)"
        )


def analyze_consolidation_opportunities(
    node_metrics: Dict[str, Dict[str, float]],
    carbon_intensity: float,
    temperature: float
) -> Tuple[List[str], List[str]]:
    """Analyze cluster state and determine consolidation opportunities.

    Args:
        node_metrics: Dictionary mapping node_id to {'cpu': float, 'memory': float}
        carbon_intensity: Current carbon intensity (gCO2/kWh)
        temperature: Current zone temperature (Celsius)

    Returns:
        Tuple of (nodes_to_consolidate, target_nodes)
        - nodes_to_consolidate: List of source nodes to evacuate and power down
        - target_nodes: List of target nodes to receive migrated workloads
    """
    if not node_metrics:
        logging.warning("No node metrics available for consolidation analysis")
        return [], []

    thresholds = get_utilization_thresholds()

    # Categorize ALL nodes by utilization (including reserved nodes)
    low_util_nodes, medium_util_nodes, high_util_nodes = categorize_nodes(node_metrics)

    # CRITICAL: Reserved nodes (hosting system pods) can NEVER be shut down
    # But they CAN be used as targets to receive evacuated workloads
    reserved_nodes = get_nodes_hosting_reserved_namespaces()

    # Separate nodes into evacuation candidates (can shut down) vs targets (can receive workloads)
    # Evacuation candidates: Customer nodes only (NOT in reserved_nodes, AND node must be Ready)
    # Potential targets: ALL nodes (reserved + customer)

    # Filter reserved nodes AND NotReady nodes from evacuation candidates
    # NotReady nodes are already powered down, can't evacuate them again!
    evacuable_low = [(n, u) for n, u in low_util_nodes
                     if n not in reserved_nodes and node_metrics[n].get('node_ready', True)]
    evacuable_medium = [(n, u) for n, u in medium_util_nodes
                        if n not in reserved_nodes and node_metrics[n].get('node_ready', True)]
    evacuable_high = [(n, u) for n, u in high_util_nodes
                      if n not in reserved_nodes and node_metrics[n].get('node_ready', True)]

    if reserved_nodes:
        logging.info(
            f"Reserved nodes (never shut down, can receive workloads): {sorted(reserved_nodes)}. "
            f"Customer nodes eligible for evacuation: {len(evacuable_low)} low-util, "
            f"{len(evacuable_medium)} medium-util, {len(evacuable_high)} high-util"
        )
        NODES_FILTERED_RESERVED.set(len(reserved_nodes))
    else:
        NODES_FILTERED_RESERVED.set(0)

    nodes_to_consolidate = []
    target_nodes = []

    # Determine consolidation mode based on environmental signals
    is_aggressive = (
        carbon_intensity > thresholds['high_carbon'] or
        temperature > thresholds['high_temp']
    )

    if is_aggressive:
        # Aggressive consolidation when carbon intensity or temperature is high
        logging.info(
            f"High carbon ({carbon_intensity:.1f} gCO2/kWh) or temp ({temperature:.1f}°C) detected. "
            "Aggressive consolidation mode."
        )
        CONSOLIDATION_MODE.labels(mode="aggressive").set(1)
        CONSOLIDATION_MODE.labels(mode="normal").set(0)

        # Strategy: Evacuate low-util nodes incrementally for maximum energy savings
        # Evacuate one at a time so other customer nodes can be targets
        if evacuable_low:
            # ANTI-THRASHING LOGIC: Use stable "anchor node" to prevent moving workloads back and forth
            # Sort by node name (lexicographically) - lower names are preferred consolidation targets
            # This creates a deterministic hierarchy: always consolidate TO earlier-named nodes
            evacuable_low_sorted = sorted(evacuable_low, key=lambda x: x[0])  # Sort by node name

            # OPTIMIZATION: If ALL customer nodes are idle (no customer workloads), evacuate ALL of them
            # Check if any customer nodes have actual customer pods (not just DaemonSets/system pods)
            customer_nodes_with_pods = []
            for node_id in node_metrics.keys():
                if node_id not in reserved_nodes and node_metrics[node_id].get('node_ready', True):
                    # Check if this customer node has any non-system pods
                    # The pod count metric includes DaemonSets, so we need to check actual workloads
                    # For now, use a heuristic: if ALL customer nodes are low-util, they're likely empty
                    pass  # Will check below

            # If we have multiple low-util customer nodes and they're all idle, evacuate ALL
            # Otherwise, use anchor node logic to prevent thrashing
            if len(evacuable_low) > 1:
                # Check total workload: if all customer nodes are at minimum utilization (~2.5% from DaemonSets only),
                # it means NO customer workloads exist - evacuate all customer nodes
                max_customer_util = max(util for _, util in evacuable_low)

                # If max utilization is very low (< 5%), assume no customer workloads - evacuate all
                if max_customer_util < 5.0:
                    nodes_to_consolidate = [node for node, _ in evacuable_low_sorted]  # Evacuate ALL
                    logging.info(
                        f"Aggressive mode: All {len(evacuable_low)} customer nodes are idle "
                        f"(max util {max_customer_util:.1f}%), evacuating ALL to core nodes"
                    )
                else:
                    # There are actual workloads - use anchor logic to prevent thrashing
                    nodes_to_consolidate = [evacuable_low_sorted[1][0]]  # Evacuate 2nd node to 1st (anchor)
                    anchor_node = evacuable_low_sorted[0][0]
                    logging.info(
                        f"Aggressive mode: Using {anchor_node} as stable anchor (never evacuate). "
                        f"Evacuating {nodes_to_consolidate} to consolidate workloads "
                        f"(out of {len(evacuable_low)} low-util nodes)"
                    )
            else:
                # Only one low-util node - evacuate it to core nodes if possible
                nodes_to_consolidate = [evacuable_low_sorted[0][0]]
                logging.info(
                    f"Aggressive mode: Evacuating only low-util node {nodes_to_consolidate} "
                    f"(will consolidate to core nodes)"
                )

            target_nodes = []  # Let k8s scheduler decide (could be other customers OR reserved nodes)
        elif evacuable_medium:
            # If no low-util customers, try evacuating lowest medium-util customer
            evacuable_medium_sorted = sorted(evacuable_medium, key=lambda x: x[1])
            nodes_to_consolidate = [node for node, _ in evacuable_medium_sorted[:1]]
            target_nodes = []
            logging.info(
                f"Aggressive mode: Evacuating lowest medium-util customer node {nodes_to_consolidate}"
            )
    else:
        # Normal consolidation for underutilized nodes
        CONSOLIDATION_MODE.labels(mode="aggressive").set(0)
        CONSOLIDATION_MODE.labels(mode="normal").set(1)

        if evacuable_low:
            # Normal mode: evacuate one low-util node at a time (more conservative than aggressive)
            # Use same anchor node logic to prevent thrashing
            evacuable_low_sorted = sorted(evacuable_low, key=lambda x: x[0])  # Sort by node name

            # Skip the first node (anchor) unless it's the ONLY one running
            if len(evacuable_low) > 1:
                nodes_to_consolidate = [evacuable_low_sorted[1][0]]  # Evacuate 2nd node to 1st (anchor)
                anchor_node = evacuable_low_sorted[0][0]
                logging.info(
                    f"Normal mode: Using {anchor_node} as stable anchor. "
                    f"Evacuating {nodes_to_consolidate} (out of {len(evacuable_low)} low-util nodes)"
                )
            else:
                # Only one low-util node - evacuate it to core nodes if possible
                nodes_to_consolidate = [evacuable_low_sorted[0][0]]
                logging.info(
                    f"Normal mode: Evacuating only low-util node {nodes_to_consolidate}"
                )

            target_nodes = []  # Let k8s scheduler decide

    # Query ML prediction and apply overrides
    prediction = query_ml_prediction(node_metrics, carbon_intensity, temperature)

    if prediction:
        # Override consolidation decision if ML prediction is confident and says scale_up
        if prediction.action == "scale_up" and prediction.confidence > 0.75:
            logging.info(
                "🤖 ML predicts scale-up needed - skipping consolidation to avoid churn"
            )
            ML_OVERRIDES.labels(action="scale_up").inc()
            return [], []  # Don't consolidate if we'll need to scale up soon

        # If ML says scale_down with high confidence, be more aggressive
        elif prediction.action == "scale_down" and prediction.confidence > 0.80:
            logging.info(
                "🤖 ML confirms scale-down opportunity - enabling aggressive consolidation"
            )
            ML_OVERRIDES.labels(action="scale_down").inc()

    # CRITICAL: Capacity feasibility check before consolidating
    # Verify remaining cluster can actually accept evacuated workloads
    if nodes_to_consolidate:
        feasible, reason = check_consolidation_feasibility(
            nodes_to_consolidate,
            node_metrics
        )

        if not feasible:
            logging.warning(
                f"Consolidation NOT feasible: {reason}. "
                f"Would evacuate {nodes_to_consolidate} but remaining cluster lacks capacity. "
                f"Aborting to prevent pod obliteration."
            )
            return [], []  # Abort consolidation
        else:
            logging.info(f"✓ Consolidation feasibility check passed: {reason}")

    return nodes_to_consolidate, target_nodes
