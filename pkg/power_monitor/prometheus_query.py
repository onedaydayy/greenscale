#!/usr/bin/env python3
"""
Prometheus client for querying node_exporter metrics.
Fetches real CPU and memory utilization from Kubernetes nodes.
"""

import requests
import logging
from typing import Optional, Dict

logger = logging.getLogger(__name__)


class PrometheusClient:
    """Client for querying Prometheus API to get node metrics."""

    def __init__(self, prometheus_url: str):
        """
        Initialize Prometheus client.

        Args:
            prometheus_url: Base URL of Prometheus server (e.g., http://prometheus:9090)
        """
        self.prometheus_url = prometheus_url.rstrip('/')
        self.query_url = f"{self.prometheus_url}/api/v1/query"

    def query(self, query_expr: str) -> Optional[Dict]:
        """
        Execute PromQL query and return result.

        Args:
            query_expr: PromQL query expression

        Returns:
            Query result data or None if query failed
        """
        try:
            response = requests.get(
                self.query_url,
                params={'query': query_expr},
                timeout=10
            )
            response.raise_for_status()
            data = response.json()

            if data['status'] != 'success':
                logger.error(f"Prometheus query failed: {data}")
                return None

            return data['data']

        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to query Prometheus: {e}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error querying Prometheus: {e}")
            return None

    def get_node_cpu_utilization(self, node_name: str) -> Optional[float]:
        """
        Get CPU utilization for a Kubernetes node (0.0 to 1.0).

        Uses node_exporter metric joined with kube_pod_info to get node name.
        Query joins node_cpu_seconds_total with kube_pod_info on pod label.

        Args:
            node_name: Kubernetes node name (e.g., "k3s-master")

        Returns:
            CPU utilization ratio (0.0 to 1.0) or None if unavailable
        """
        # Join node_cpu_seconds_total with kube_pod_info to get node name
        # This works because kube_pod_info has both pod and node labels
        query = (
            f'1 - avg('
            f'  rate(node_cpu_seconds_total{{mode="idle"}}[2m])'
            f'  * on(pod) group_left(node)'
            f'  kube_pod_info{{pod=~".*node-exporter.*"}}'
            f') by (node)'
        )

        result = self.query(query)
        if not result or not result.get('result'):
            logger.warning(f"No CPU metrics found (join query failed)")
            return None

        # Find the result for our specific node
        try:
            for item in result['result']:
                if item['metric'].get('node') == node_name:
                    value = float(item['value'][1])
                    # Clamp to valid range [0, 1]
                    return max(0.0, min(1.0, value))

            logger.warning(f"No CPU metrics found for node {node_name}")
            return None
        except (IndexError, KeyError, ValueError) as e:
            logger.error(f"Failed to parse CPU utilization for {node_name}: {e}")
            return None

    def get_node_memory_utilization(self, node_name: str) -> Optional[float]:
        """
        Get memory utilization for a Kubernetes node (0.0 to 1.0).

        Uses node_exporter metrics joined with kube_pod_info to get node name.
        Query joins memory metrics with kube_pod_info on pod label.

        Args:
            node_name: Kubernetes node name (e.g., "k3s-master")

        Returns:
            Memory utilization ratio (0.0 to 1.0) or None if unavailable
        """
        # Join memory metrics with kube_pod_info to get node name
        query = (
            f'1 - avg('
            f'  (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)'
            f'  * on(pod) group_left(node)'
            f'  kube_pod_info{{pod=~".*node-exporter.*"}}'
            f') by (node)'
        )

        result = self.query(query)
        if not result or not result.get('result'):
            logger.warning(f"No memory metrics found (join query failed)")
            return None

        # Find the result for our specific node
        try:
            for item in result['result']:
                if item['metric'].get('node') == node_name:
                    value = float(item['value'][1])
                    # Clamp to valid range [0, 1]
                    return max(0.0, min(1.0, value))

            logger.warning(f"No memory metrics found for node {node_name}")
            return None
        except (IndexError, KeyError, ValueError) as e:
            logger.error(f"Failed to parse memory utilization for {node_name}: {e}")
            return None

    def get_node_metrics(self, node_name: str) -> Dict[str, Optional[float]]:
        """
        Get both CPU and memory utilization for a node.

        Args:
            node_name: Kubernetes node name

        Returns:
            Dictionary with 'cpu' and 'memory' keys (values 0.0-1.0 or None)
        """
        return {
            'cpu': self.get_node_cpu_utilization(node_name),
            'memory': self.get_node_memory_utilization(node_name)
        }
