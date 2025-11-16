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

    # Categorize nodes by utilization
    low_util_nodes, medium_util_nodes, high_util_nodes = categorize_nodes(node_metrics)

    # Filter out nodes hosting reserved namespaces (GreenScale, monitoring, datastore)
    # Check environment variable FIRST for demo mode override
    if os.getenv('DISABLE_RESERVED_FILTER', 'false').lower() == 'true':
        logging.warning("⚠️ DEMO MODE: Reserved namespace filter DISABLED via env var - ALL nodes eligible for consolidation")
        reserved_nodes = set()
    else:
        # PRODUCTION: Smart filtering - only exclude nodes where >50% of pods are critical
        from k8s_integration import get_node_pod_breakdown
        reserved_nodes = set()
        all_nodes_with_reserved = get_nodes_hosting_reserved_namespaces()
        
        for node in all_nodes_with_reserved:
            pod_breakdown = get_node_pod_breakdown(node)
            if pod_breakdown:
                critical_ratio = pod_breakdown['critical_pods'] / max(pod_breakdown['total_pods'], 1)
                # Only filter if >50% of pods are critical infrastructure
                if critical_ratio > 0.5:
                    reserved_nodes.add(node)
                    logging.info(f"Node {node} filtered: {critical_ratio:.0%} critical pods")

    if reserved_nodes:
        # Remove reserved nodes from all utilization categories
        original_low_count = len(low_util_nodes)
        original_medium_count = len(medium_util_nodes)
        original_high_count = len(high_util_nodes)

        low_util_nodes = [(n, u) for n, u in low_util_nodes if n not in reserved_nodes]
        medium_util_nodes = [(n, u) for n, u in medium_util_nodes if n not in reserved_nodes]
        high_util_nodes = [(n, u) for n, u in high_util_nodes if n not in reserved_nodes]

        filtered_count = (
            (original_low_count - len(low_util_nodes)) +
            (original_medium_count - len(medium_util_nodes)) +
            (original_high_count - len(high_util_nodes))
        )

        if filtered_count > 0:
            logging.info(
                f"Filtered {filtered_count} nodes hosting reserved namespaces: {sorted(reserved_nodes)}. "
                f"Available for consolidation: {len(low_util_nodes)} low-util, "
                f"{len(medium_util_nodes)} medium-util, {len(high_util_nodes)} high-util"
            )
            NODES_FILTERED_RESERVED.set(filtered_count)
        else:
            NODES_FILTERED_RESERVED.set(0)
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

        if low_util_nodes:
            # Prefer low utilization nodes
            nodes_to_consolidate = [node for node, _ in low_util_nodes]
            target_nodes = [node for node, _ in medium_util_nodes[:len(medium_util_nodes)//2]]
        elif len(medium_util_nodes) >= 2:
            # If no low nodes, consolidate lowest medium nodes
            medium_util_nodes_sorted = sorted(medium_util_nodes, key=lambda x: x[1])
            nodes_to_consolidate = [node for node, _ in medium_util_nodes_sorted[:1]]
            target_nodes = [node for node, _ in medium_util_nodes_sorted[1:2]]
            logging.info(
                f"Aggressive mode: Consolidating medium nodes {nodes_to_consolidate} to {target_nodes}"
            )
    else:
        # Normal consolidation for underutilized nodes
        CONSOLIDATION_MODE.labels(mode="aggressive").set(0)
        CONSOLIDATION_MODE.labels(mode="normal").set(1)

        if len(low_util_nodes) >= 2:
            # Consolidate lowest utilized nodes
            nodes_to_consolidate = [node for node, _ in low_util_nodes[:len(low_util_nodes)//2]]
            target_nodes = [node for node, _ in medium_util_nodes[:len(nodes_to_consolidate)]]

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

    return nodes_to_consolidate, target_nodes
