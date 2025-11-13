"""Prometheus metrics definitions and query functions for Consolidation Engine.

This module provides:
- Metric definitions (Counter, Gauge, Histogram) for observability
- Prometheus query functions for cluster metrics
- Integration health tracking
- Metrics server initialization
"""

import os
import logging
import time
from typing import Dict, List, Optional

import requests
from prometheus_client import Counter, Histogram, Gauge, start_http_server


# ============================================================================
# METRIC DEFINITIONS
# ============================================================================

# RPC Metrics
RPC_REQUESTS = Counter(
    "consolidation_engine_rpc_requests_total",
    "Total RPC requests",
    ["method", "status"]
)
RPC_ERRORS = Counter(
    "consolidation_engine_rpc_errors_total",
    "Total RPC errors",
    ["method", "error_type"]
)
RPC_LATENCY = Histogram(
    "consolidation_engine_rpc_latency_seconds",
    "RPC latency",
    ["method"]
)

# Environmental Signals
CARBON_INTENSITY = Gauge(
    "consolidation_engine_last_carbon_g_per_kwh",
    "Last observed carbon intensity"
)
ZONE_TEMPERATURE = Gauge(
    "consolidation_engine_last_zone_temperature_c",
    "Last zone temperature"
)

# Cluster Metrics
CLUSTER_CPU = Gauge(
    "consolidation_engine_cluster_cpu_utilization_ratio",
    "Cluster CPU utilization"
)
CLUSTER_MEMORY = Gauge(
    "consolidation_engine_cluster_memory_utilization_ratio",
    "Cluster memory utilization"
)

# Consolidation Metrics
CONSOLIDATIONS_EXECUTED = Counter(
    "consolidation_engine_consolidations_total",
    "Total consolidations executed",
    ["status"]
)
CONSOLIDATIONS_FAILED = Counter(
    "consolidation_engine_consolidations_failed_total",
    "Total failed consolidations",
    ["reason"]
)
ENERGY_SAVED_KWH = Counter(
    "consolidation_engine_energy_saved_kwh",
    "Estimated energy saved (kWh)"
)
COST_SAVED_USD = Counter(
    "consolidation_engine_cost_saved_usd",
    "Estimated cost saved (USD)"
)

# Integration Health
INTEGRATION_HEALTH = Gauge(
    "consolidation_engine_integration_health",
    "Integration health status (1=healthy, 0=unhealthy)",
    ["service"]
)
PROMETHEUS_QUERY_FAILURES = Counter(
    "consolidation_engine_prometheus_query_failures_total",
    "Prometheus query failures"
)

# Decision Engine Coordination
DECISION_ENGINE_TRIGGERS = Counter(
    "consolidation_engine_decision_engine_triggers_total",
    "Triggers from Decision Engine"
)
PLACEMENT_NOTIFICATIONS = Counter(
    "consolidation_engine_placement_notifications_total",
    "Placement notifications received"
)

# Predictive Engine Integration
PREDICTIVE_ENGINE_CALLS = Counter(
    "consolidation_engine_predictive_calls_total",
    "Total calls to predictive engine",
    ["status"]
)
PREDICTIVE_ENGINE_LATENCY = Histogram(
    "consolidation_engine_predictive_latency_seconds",
    "Latency of predictive engine calls"
)
ML_OVERRIDES = Counter(
    "consolidation_engine_ml_overrides_total",
    "Times ML prediction overrode heuristic decision",
    ["action"]
)

# Detailed Pod & Node Metrics
PODS_MIGRATED = Counter(
    "consolidation_engine_pods_migrated_total",
    "Total pods migrated during consolidation"
)
PODS_EVICTED = Counter(
    "consolidation_engine_pods_evicted_total",
    "Total pods evicted during consolidation"
)
NODES_CORDONED = Counter(
    "consolidation_engine_nodes_cordoned_total",
    "Total nodes cordoned for consolidation"
)

# Consolidation Mode & Node Availability
CONSOLIDATION_MODE = Gauge(
    "consolidation_engine_mode",
    "Current consolidation mode (0=normal, 1=aggressive)",
    ["mode"]
)
NODES_AVAILABLE = Gauge(
    "consolidation_engine_nodes_available",
    "Number of nodes available for consolidation",
    ["utilization"]
)
NODES_FILTERED_RESERVED = Gauge(
    "consolidation_engine_nodes_filtered_reserved",
    "Number of nodes filtered from consolidation due to hosting reserved namespaces"
)

# Power Management Metrics
POWER_ACTIONS = Counter(
    "consolidation_engine_power_actions_total",
    "Power management actions performed",
    ["node", "action", "status"]
)
MIGRATION_DURATION = Histogram(
    "consolidation_engine_migration_duration_seconds",
    "Time to complete pod migrations"
)
NODES_QUERIED = Counter(
    "consolidation_engine_nodes_queried_total",
    "Node metadata queries",
    ["source"]
)
NODES_POWERED_DOWN = Counter(
    "consolidation_engine_nodes_powered_down_total",
    "Total nodes powered down during consolidation"
)

# Per-Node Consolidation Tracking
CONSOLIDATIONS_PER_NODE = Counter(
    "consolidation_engine_node_consolidations_total",
    "Total consolidations per source node",
    ["source_node", "status"]
)

# Consolidation Mode Tracking
CONSOLIDATION_MODE_COUNTER = Counter(
    "consolidation_engine_mode_switches_total",
    "Total consolidation mode switches",
    ["from_mode", "to_mode"]
)

# Backwards-compatible aliases (for older code/tests)
GAUGE_CPU = CLUSTER_CPU
GAUGE_MEM = CLUSTER_MEMORY


# ============================================================================
# METRICS SERVER
# ============================================================================

def start_metrics_server():
    """Start the Prometheus metrics HTTP server."""
    mport = int(os.getenv("METRICS_PORT", "9000"))
    start_http_server(mport)
    logging.info("ConsolidationEngine metrics server on :%d", mport)


# ============================================================================
# PROMETHEUS QUERY FUNCTIONS
# ============================================================================

def query_prometheus(promql: str, max_retries: int = 3) -> Optional[float]:
    """Query Prometheus for single-value metrics with retry logic.

    Args:
        promql: PromQL query string
        max_retries: Maximum number of retry attempts

    Returns:
        Float value if successful, None if query failed
    """
    base = os.getenv(
        "PROMETHEUS_BASE_URL",
        "http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090",
    )

    for attempt in range(max_retries):
        try:
            r = requests.get(
                f"{base}/api/v1/query",
                params={"query": promql},
                timeout=5
            )
            r.raise_for_status()
            data = r.json()["data"]["result"]

            if not data:
                return None

            # Update integration health on success
            INTEGRATION_HEALTH.labels(service="prometheus").set(1)
            return float(data[0]["value"][1])

        except (requests.Timeout, requests.ConnectionError) as e:
            PROMETHEUS_QUERY_FAILURES.inc()
            if attempt < max_retries - 1:
                wait_time = 2 ** attempt  # Exponential backoff
                logging.warning(
                    f"Prometheus query failed (attempt {attempt + 1}/{max_retries}), "
                    f"retrying in {wait_time}s: {e}"
                )
                time.sleep(wait_time)
            else:
                logging.error(f"Prometheus query failed after {max_retries} attempts: {e}")
                INTEGRATION_HEALTH.labels(service="prometheus").set(0)
                return None
        except Exception as e:
            PROMETHEUS_QUERY_FAILURES.inc()
            logging.warning(f"Prometheus query failed: {e}")
            INTEGRATION_HEALTH.labels(service="prometheus").set(0)
            return None

    return None


def query_prometheus_multi(promql: str, max_retries: int = 3) -> List[Dict]:
    """Query Prometheus for multi-value metrics with retry logic.

    Args:
        promql: PromQL query string
        max_retries: Maximum number of retry attempts

    Returns:
        List of result dictionaries if successful, empty list if query failed
    """
    base = os.getenv(
        "PROMETHEUS_BASE_URL",
        "http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090",
    )

    for attempt in range(max_retries):
        try:
            r = requests.get(
                f"{base}/api/v1/query",
                params={"query": promql},
                timeout=5
            )
            r.raise_for_status()
            result = r.json()["data"]["result"]

            logging.info(f"Prometheus query '{promql}' returned {len(result)} results")
            INTEGRATION_HEALTH.labels(service="prometheus").set(1)
            return result

        except (requests.Timeout, requests.ConnectionError) as e:
            PROMETHEUS_QUERY_FAILURES.inc()
            if attempt < max_retries - 1:
                wait_time = 2 ** attempt
                logging.warning(
                    f"Prometheus multi-query failed (attempt {attempt + 1}/{max_retries}), "
                    f"retrying in {wait_time}s: {e}"
                )
                time.sleep(wait_time)
            else:
                logging.error(f"Prometheus multi-query failed after {max_retries} attempts: {e}")
                INTEGRATION_HEALTH.labels(service="prometheus").set(0)
                return []
        except Exception as e:
            PROMETHEUS_QUERY_FAILURES.inc()
            logging.error(f"Prometheus multi-query failed for '{promql}': {e}")
            INTEGRATION_HEALTH.labels(service="prometheus").set(0)
            return []

    return []


def get_node_metrics() -> Dict[str, Dict[str, float]]:
    """Get per-node CPU and memory utilization using GreenScale custom metrics.

    Returns:
        Dictionary mapping node_id to {cpu: float, memory: float} metrics
        Values are ratios from 0.0 to 1.0
    """
    node_metrics = {}

    # Get node CPU utilization from GreenScale exporter (returns percentage)
    cpu_query = 'greenscale_node_cpu_utilization_percent'
    cpu_data = query_prometheus_multi(cpu_query)
    logging.info(f"CPU query returned {len(cpu_data)} results")

    # Get node memory utilization from GreenScale exporter (returns percentage)
    mem_query = 'greenscale_node_memory_utilization_percent'
    mem_data = query_prometheus_multi(mem_query)
    logging.info(f"Memory query returned {len(mem_data)} results")

    # Combine metrics by node (convert percentage to ratio 0-1)
    for item in cpu_data:
        node = item.get('metric', {}).get('node_id', '')
        logging.debug(f"CPU metric item: {item}")
        if node:
            if node not in node_metrics:
                node_metrics[node] = {}
            # Convert percentage to ratio (0-100 -> 0-1)
            cpu_val = float(item.get('value', [0, 0])[1]) / 100.0
            node_metrics[node]['cpu'] = cpu_val
            logging.info(f"Node {node}: CPU={cpu_val:.2f}")

    for item in mem_data:
        node = item.get('metric', {}).get('node_id', '')
        if node:
            if node not in node_metrics:
                node_metrics[node] = {}
            # Convert percentage to ratio (0-100 -> 0-1)
            mem_val = float(item.get('value', [0, 0])[1]) / 100.0
            node_metrics[node]['memory'] = mem_val
            logging.info(f"Node {node}: Memory={mem_val:.2f}")

    logging.info(f"Total nodes found: {len(node_metrics)}")
    return node_metrics
