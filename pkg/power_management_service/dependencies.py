"""Dependency injection functions for FastAPI."""
import logging
import os
from typing import Annotated

import requests
from fastapi import Request, Depends
from prometheus_client import Gauge

from services import NodeService

# Prometheus metrics - Basic stats
PMS_NODES_TOTAL = Gauge("pms_nodes_total", "Total registered nodes")
PMS_NODES_RUNNING = Gauge("pms_nodes_running", "Number of nodes in running state")
PMS_NODES_STOPPED = Gauge("pms_nodes_stopped", "Number of nodes in stopped state")

# Prometheus metrics - Per-node detailed metrics (required by Grafana dashboard)
GREENSCALE_NODE_POWER_STATE = Gauge(
    "greenscale_node_power_state",
    "Node power state (0=stopped, 1=running, 2=standby)",
    ["node_id", "zone", "vm_name"]
)
GREENSCALE_NODE_POWER_CONSUMPTION = Gauge(
    "greenscale_node_power_consumption_watts",
    "Estimated power consumption in watts",
    ["node_id", "zone"]
)
GREENSCALE_NODE_CPU_UTILIZATION = Gauge(
    "greenscale_node_cpu_utilization_percent",
    "CPU utilization percentage",
    ["node_id", "zone"]
)
GREENSCALE_NODE_MEMORY_UTILIZATION = Gauge(
    "greenscale_node_memory_utilization_percent",
    "Memory utilization percentage",
    ["node_id", "zone"]
)


def get_node_service(request: Request) -> NodeService:
    """Dependency to get NodeService from application state.

    Args:
        request: FastAPI Request object

    Returns:
        NodeService instance from app.state
    """
    return request.app.state.node_service


def query_prometheus_for_node_metrics(node_id: str) -> tuple[float, float]:
    """Query Prometheus for real CPU and memory metrics for a node.

    Queries node_exporter metrics from Prometheus to get real CPU/memory utilization.

    Args:
        node_id: The node ID (e.g., "k3s-master", "k3s-agent1")

    Returns:
        Tuple of (cpu_percent, memory_percent)
        Returns (0.0, 0.0) if Prometheus is unavailable or metrics not found
    """
    prom_url = os.getenv("PROMETHEUS_BASE_URL", "http://monitoring-kube-prometheus-prometheus.monitoring.svc.cluster.local:9090")

    try:
        # Query CPU utilization (1 - idle percentage)
        # This uses node_exporter's node_cpu_seconds_total metric
        # Try multiple patterns: node_id in instance label, or any instance with :9100 port
        cpu_queries = [
            f'100 * (1 - avg by (instance) (rate(node_cpu_seconds_total{{mode="idle",instance=~".*{node_id}.*"}}[2m])))',
            f'100 * (1 - avg by (instance) (rate(node_cpu_seconds_total{{mode="idle",instance=~".*:9100"}}[2m]))) and on(instance) node_uname_info{{nodename=~".*{node_id}.*"}}',
            '100 * (1 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[2m])))'
        ]
        
        cpu_util = 0.0
        for cpu_query in cpu_queries:
            try:
                cpu_response = requests.get(
                    f"{prom_url}/api/v1/query",
                    params={"query": cpu_query},
                    timeout=5
                )
                if cpu_response.status_code == 200:
                    cpu_data = cpu_response.json()
                    if cpu_data.get("status") == "success" and cpu_data.get("data", {}).get("result"):
                        results = cpu_data["data"]["result"]
                        if results:
                            # For multiple results, take average or find matching node
                            cpu_util = float(results[0]["value"][1])
                            break
            except Exception as e:
                logging.debug(f"CPU query failed: {cpu_query}: {e}")
                continue

        # Query memory utilization
        # Uses node_exporter's memory metrics
        mem_queries = [
            f'100 * (1 - (node_memory_MemAvailable_bytes{{instance=~".*{node_id}.*"}} / node_memory_MemTotal_bytes{{instance=~".*{node_id}.*"}})))',
            f'100 * (1 - (node_memory_MemAvailable_bytes{{instance=~".*:9100"}} / node_memory_MemTotal_bytes{{instance=~".*:9100"}})) and on(instance) node_uname_info{{nodename=~".*{node_id}.*"}}',
            '100 * (1 - (node_memory_MemAvailable_bytes{instance=~".*:9100"} / node_memory_MemTotal_bytes{instance=~".*:9100"}))'
        ]
        
        mem_util = 0.0
        for mem_query in mem_queries:
            try:
                mem_response = requests.get(
                    f"{prom_url}/api/v1/query",
                    params={"query": mem_query},
                    timeout=5
                )
                if mem_response.status_code == 200:
                    mem_data = mem_response.json()
                    if mem_data.get("status") == "success" and mem_data.get("data", {}).get("result"):
                        results = mem_data["data"]["result"]
                        if results:
                            mem_util = float(results[0]["value"][1])
                            break
            except Exception as e:
                logging.debug(f"Memory query failed: {mem_query}: {e}")
                continue

        logging.debug(f"Queried Prometheus for {node_id}: CPU={cpu_util:.1f}%, Memory={mem_util:.1f}%")
        return cpu_util, mem_util

    except Exception as e:
        logging.debug(f"Failed to query Prometheus for {node_id}: {e}")
        return 0.0, 0.0


def update_prometheus_metrics(service: Annotated[NodeService, Depends(get_node_service)]):
    """Update all Prometheus metrics from node data.

    Updates both summary metrics (total, running, stopped) and detailed per-node
    metrics (power state, consumption, CPU/memory utilization).

    Args:
        service: NodeService instance
    """
    try:
        # Update summary stats
        stats = service.get_node_stats()
        PMS_NODES_TOTAL.set(stats["total"])
        PMS_NODES_RUNNING.set(stats["running"])
        PMS_NODES_STOPPED.set(stats["stopped"])

        # Update detailed per-node metrics
        node_ids = service.list_nodes()
        for node_id in node_ids:
            node_info = service.get_node(node_id)
            if not node_info:
                continue

            # Extract labels
            zone = node_info.metadata.zone
            vm_name = node_info.metadata.multipass_vm_name or "unknown"

            # Power state: 0=stopped, 1=running, 2=standby (not currently used)
            power_state_value = 1 if node_info.state.power_state == "running" else 0
            GREENSCALE_NODE_POWER_STATE.labels(
                node_id=node_id,
                zone=zone,
                vm_name=vm_name
            ).set(power_state_value)

            # CPU and Memory utilization
            # Query Prometheus for real CPU/memory metrics from node_exporter
            cpu_util, mem_util = query_prometheus_for_node_metrics(node_id)

            # Power consumption estimation (dynamic based on CPU utilization)
            # Power scales from 50% (idle) to 100% (full load) based on CPU usage
            base_power = node_info.metadata.hardware.power_draw_watts or 100.0  # Default 100W if not set

            # If we can query metrics from Prometheus, treat node as running
            # (node_exporter only reports metrics for running nodes)
            has_metrics = cpu_util > 0 or mem_util > 0
            is_effectively_running = node_info.state.power_state == "running" or has_metrics

            if is_effectively_running:
                # Scale power based on CPU utilization: 50% base + 50% proportional to CPU
                # This reflects that servers consume significant power even when idle
                cpu_ratio = cpu_util / 100.0
                power_watts = base_power * (0.5 + 0.5 * cpu_ratio)
            else:
                # Node is truly offline
                power_watts = 0.0

            GREENSCALE_NODE_POWER_CONSUMPTION.labels(
                node_id=node_id,
                zone=zone
            ).set(power_watts)

            GREENSCALE_NODE_CPU_UTILIZATION.labels(
                node_id=node_id,
                zone=zone
            ).set(cpu_util)

            GREENSCALE_NODE_MEMORY_UTILIZATION.labels(
                node_id=node_id,
                zone=zone
            ).set(mem_util)

    except Exception as e:
        print(f"[Dependencies] Error updating Prometheus metrics: {e}")


# Type alias for cleaner annotations
NodeServiceDep = Annotated[NodeService, Depends(get_node_service)]
