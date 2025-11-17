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

# Kubernetes API client for querying pod resource requests
try:
    from kubernetes import client, config
    K8S_AVAILABLE = True
except ImportError:
    K8S_AVAILABLE = False
    logging.error(
        "kubernetes library not installed. Consolidation engine requires kubernetes library. "
        "Install with: pip install kubernetes>=28.0.0"
    )

# Initialize Kubernetes API client (lazy initialization)
_k8s_core_v1 = None

def _get_k8s_client():
    """Get or initialize Kubernetes CoreV1Api client."""
    global _k8s_core_v1
    if _k8s_core_v1 is None and K8S_AVAILABLE:
        try:
            config.load_incluster_config()
            logging.info("Using in-cluster Kubernetes config for consolidation engine")
        except config.ConfigException:
            try:
                config.load_kube_config()
                logging.info("Using local kubeconfig for consolidation engine")
            except config.ConfigException:
                logging.warning("No Kubernetes config found - k8s queries will fail")
                return None
        _k8s_core_v1 = client.CoreV1Api()
    return _k8s_core_v1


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


def _get_node_capacity_from_k8s(node_id: str) -> Dict[str, float]:
    """Query Kubernetes API for node capacity and current resource requests.

    This is more reliable than Prometheus metrics because:
    - Always available (doesn't depend on Prometheus scraping)
    - Matches Kubernetes scheduler's view of resources
    - No delay or missing data issues

    Args:
        node_id: Node identifier (k8s node name)

    Returns:
        Dict with 'cpu_capacity', 'memory_capacity', 'cpu_requested', 'memory_requested'
    """
    v1 = _get_k8s_client()
    if not v1:
        logging.warning(f"K8s client not available, cannot query {node_id} capacity")
        return {
            "cpu_capacity": 0.0,
            "memory_capacity": 0.0,
            "cpu_requested": 0.0,
            "memory_requested": 0.0,
        }

    try:
        # Get node capacity
        node = v1.read_node(node_id)
        allocatable = node.status.allocatable or {}

        # Parse CPU capacity (in cores)
        cpu_capacity_str = allocatable.get("cpu", "0")
        if cpu_capacity_str.endswith("m"):
            cpu_capacity = int(cpu_capacity_str[:-1]) / 1000.0
        else:
            cpu_capacity = float(cpu_capacity_str)

        # Parse memory capacity (in bytes, convert to GB)
        mem_capacity_str = allocatable.get("memory", "0")
        if mem_capacity_str.endswith("Ki"):
            mem_capacity = int(mem_capacity_str[:-2]) * 1024 / (1024 ** 3)
        elif mem_capacity_str.endswith("Mi"):
            mem_capacity = int(mem_capacity_str[:-2]) * 1024 * 1024 / (1024 ** 3)
        elif mem_capacity_str.endswith("Gi"):
            mem_capacity = int(mem_capacity_str[:-2])
        else:
            mem_capacity = int(mem_capacity_str) / (1024 ** 3)

        # Query all pods on this node
        field_selector = f"spec.nodeName={node_id}"
        pods = v1.list_pod_for_all_namespaces(field_selector=field_selector)

        total_cpu_millicores = 0
        total_memory_bytes = 0

        for pod in pods.items:
            # Skip pods that aren't running
            if pod.status.phase not in ["Running", "Pending"]:
                continue

            # Sum requests from all containers
            if pod.spec.containers:
                for container in pod.spec.containers:
                    if container.resources and container.resources.requests:
                        # Parse CPU request
                        cpu_req = container.resources.requests.get("cpu", "0")
                        if cpu_req.endswith("m"):
                            total_cpu_millicores += int(cpu_req[:-1])
                        else:
                            total_cpu_millicores += int(float(cpu_req) * 1000)

                        # Parse memory request
                        mem_req = container.resources.requests.get("memory", "0")
                        if mem_req.endswith("Ki"):
                            total_memory_bytes += int(mem_req[:-2]) * 1024
                        elif mem_req.endswith("Mi"):
                            total_memory_bytes += int(mem_req[:-2]) * 1024 * 1024
                        elif mem_req.endswith("Gi"):
                            total_memory_bytes += int(mem_req[:-2]) * 1024 * 1024 * 1024
                        else:
                            total_memory_bytes += int(mem_req)

        cpu_requested = total_cpu_millicores / 1000.0
        memory_requested = total_memory_bytes / (1024 ** 3)

        logging.info(
            f"✓ K8S API: {node_id} capacity={cpu_capacity:.2f}CPU/{mem_capacity:.2f}GB, "
            f"requested={cpu_requested:.2f}CPU/{memory_requested:.2f}GB"
        )

        return {
            "cpu_capacity": cpu_capacity,
            "memory_capacity": mem_capacity,
            "cpu_requested": cpu_requested,
            "memory_requested": memory_requested,
        }

    except Exception as e:
        logging.warning(f"Failed to query k8s for {node_id} capacity: {e}")
        return {
            "cpu_capacity": 0.0,
            "memory_capacity": 0.0,
            "cpu_requested": 0.0,
            "memory_requested": 0.0,
        }


def get_node_metrics() -> Dict[str, Dict[str, float]]:
    """Get per-node CPU and memory utilization using Kubernetes API.

    This queries the Kubernetes API directly for node capacity and pod resource requests,
    which is more reliable than Prometheus metrics.

    Returns:
        Dictionary mapping node_id to {cpu: float, memory: float} metrics
        Values are ratios from 0.0 to 1.0
    """
    node_metrics = {}

    v1 = _get_k8s_client()
    if not v1:
        logging.error("K8s client not available - cannot query node metrics")
        return node_metrics

    try:
        # List all nodes in the cluster
        nodes = v1.list_node()

        for node in nodes.items:
            node_id = node.metadata.name

            # Check if node is Ready (skip NotReady/stopped nodes from consolidation)
            node_ready = False
            if node.status and node.status.conditions:
                for condition in node.status.conditions:
                    if condition.type == "Ready":
                        node_ready = (condition.status == "True")
                        break

            # Get capacity and requests from K8s API
            data = _get_node_capacity_from_k8s(node_id)

            # Calculate utilization ratios
            cpu_util = 0.0
            mem_util = 0.0

            if data["cpu_capacity"] > 0:
                cpu_util = data["cpu_requested"] / data["cpu_capacity"]

            if data["memory_capacity"] > 0:
                mem_util = data["memory_requested"] / data["memory_capacity"]

            # Include both ratios AND raw capacity/requested values for feasibility checks
            # IMPORTANT: Include node_ready status to filter stopped nodes from consolidation
            node_metrics[node_id] = {
                "cpu": cpu_util,
                "memory": mem_util,
                "cpu_capacity": data["cpu_capacity"],
                "memory_capacity": data["memory_capacity"],
                "cpu_requested": data["cpu_requested"],
                "memory_requested": data["memory_requested"],
                "node_ready": node_ready,  # NEW: Track if node is actually running
            }

            ready_status = "Ready" if node_ready else "NotReady"
            logging.info(
                f"Node {node_id}: {ready_status}, CPU={cpu_util:.2%}, Memory={mem_util:.2%} "
                f"(capacity={data['cpu_capacity']:.2f}CPU/{data['memory_capacity']:.2f}GB, "
                f"requested={data['cpu_requested']:.2f}CPU/{data['memory_requested']:.2f}GB)"
            )

        logging.info(f"Total nodes found via K8s API: {len(node_metrics)}")

    except Exception as e:
        logging.error(f"Failed to query nodes from K8s API: {e}")

    return node_metrics
