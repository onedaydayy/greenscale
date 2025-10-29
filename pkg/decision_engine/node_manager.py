"""
Node data manager for fetching node information from etcd and Prometheus.

Provides interface to retrieve node metadata, state, and current utilization.
"""

import os
import json
import logging
from typing import List, Dict, Optional
import etcd3
import requests

from decision_logic import NodeCandidate


class NodeManager:
    """Manages node data fetching from etcd and Prometheus."""

    def __init__(self):
        """Initialize NodeManager with etcd and Prometheus connections."""
        # etcd connection
        etcd_endpoints = os.getenv(
            "ETCD_ENDPOINTS",
            "etcd.datastore.svc.cluster.local:2379"
        )
        host, port = self._parse_etcd_endpoint(etcd_endpoints)
        self.etcd_client = etcd3.client(host=host, port=int(port))

        # Prometheus connection
        self.prometheus_base = os.getenv(
            "PROMETHEUS_BASE_URL",
            "http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090",
        )

        logging.info(f"NodeManager initialized: etcd={host}:{port}, prom={self.prometheus_base}")

    def _parse_etcd_endpoint(self, endpoints: str) -> tuple:
        """Parse etcd endpoint string to (host, port)."""
        # Handle comma-separated endpoints (take first)
        endpoint = endpoints.split(",")[0].strip()

        # Remove protocol if present
        if "://" in endpoint:
            endpoint = endpoint.split("://")[1]

        # Split host:port
        if ":" in endpoint:
            host, port = endpoint.rsplit(":", 1)
            return host, port
        return endpoint, "2379"  # Default etcd port

    def _query_prometheus(self, promql: str) -> Optional[float]:
        """
        Query Prometheus and return scalar value.

        Args:
            promql: PromQL query string

        Returns:
            Float value from query result, or None if query fails
        """
        try:
            r = requests.get(
                f"{self.prometheus_base}/api/v1/query",
                params={"query": promql},
                timeout=3,
            )
            r.raise_for_status()
            data = r.json()["data"]["result"]
            if not data:
                return None
            # Return first value[1] (the metric value)
            return float(data[0]["value"][1])
        except Exception as e:
            logging.warning(f"Prometheus query failed: {e}")
            return None

    def _get_node_metadata(self, node_id: str) -> Optional[Dict]:
        """
        Fetch node metadata from etcd.

        Args:
            node_id: Node identifier

        Returns:
            Node metadata dict, or None if not found
        """
        key = f"/greenscale/nodes/{node_id}/metadata"
        try:
            value, _ = self.etcd_client.get(key)
            if value is None:
                return None
            return json.loads(value.decode("utf-8"))
        except Exception as e:
            logging.warning(f"Failed to fetch metadata for {node_id}: {e}")
            return None

    def _get_node_state(self, node_id: str) -> Optional[Dict]:
        """
        Fetch node state from etcd.

        Args:
            node_id: Node identifier

        Returns:
            Node state dict, or None if not found
        """
        key = f"/greenscale/nodes/{node_id}/state"
        try:
            value, _ = self.etcd_client.get(key)
            if value is None:
                return None
            return json.loads(value.decode("utf-8"))
        except Exception as e:
            logging.warning(f"Failed to fetch state for {node_id}: {e}")
            return None

    def _get_node_utilization(self, node_id: str) -> Dict[str, float]:
        """
        Query Prometheus for current node resource utilization.

        Args:
            node_id: Node identifier (matches instance label in Prometheus)

        Returns:
            Dict with 'cpu_utilization' and 'memory_utilization' (0-1 range)
        """
        # Query CPU utilization: 1 - idle time
        cpu_query = (
            f'1 - avg by (instance) '
            f'(rate(node_cpu_seconds_total{{mode="idle",instance=~".*{node_id}.*"}}[2m]))'
        )
        cpu_util = self._query_prometheus(cpu_query)

        # Query memory utilization: 1 - (available / total)
        mem_query = (
            f'1 - (node_memory_MemAvailable_bytes{{instance=~".*{node_id}.*"}} / '
            f'node_memory_MemTotal_bytes{{instance=~".*{node_id}.*"}})'
        )
        mem_util = self._query_prometheus(mem_query)

        return {
            "cpu_utilization": cpu_util if cpu_util is not None else 0.0,
            "memory_utilization": mem_util if mem_util is not None else 0.0,
        }

    def list_all_nodes(self) -> List[str]:
        """
        List all registered node IDs from etcd.

        Returns:
            List of node IDs
        """
        try:
            # List all keys under /greenscale/nodes/
            prefix = "/greenscale/nodes/"
            node_ids = set()

            for value, metadata in self.etcd_client.get_prefix(prefix):
                # Extract node_id from key like /greenscale/nodes/{node_id}/metadata
                key = metadata.key.decode("utf-8")
                parts = key.replace(prefix, "").split("/")
                if parts:
                    node_ids.add(parts[0])

            return sorted(list(node_ids))
        except Exception as e:
            logging.error(f"Failed to list nodes from etcd: {e}")
            return []

    def get_node_candidate(self, node_id: str) -> Optional[NodeCandidate]:
        """
        Fetch complete node information and build NodeCandidate.

        Args:
            node_id: Node identifier

        Returns:
            NodeCandidate object, or None if node not found or data incomplete
        """
        # Fetch metadata and state
        metadata = self._get_node_metadata(node_id)
        state = self._get_node_state(node_id)

        if not metadata or not state:
            logging.warning(f"Incomplete data for node {node_id}")
            return None

        # Extract hardware specs
        hardware = metadata.get("hardware", {})
        cpu_cores = hardware.get("cpu_cores", 0)
        memory_gb = hardware.get("memory_gb", 0)
        power_draw = hardware.get("power_draw_watts", 0)
        zone = metadata.get("zone", "unknown")
        power_state = state.get("power_state", "stopped")

        # Extract sustainability signal metadata
        location = metadata.get("location", "US")  # Country code for carbon intensity
        hvac_zone = metadata.get("hvac_zone", "default")  # HVAC zone for thermal data

        # Calculate available resources
        if power_state == "running":
            # Query Prometheus for current utilization
            utilization = self._get_node_utilization(node_id)
            cpu_used = cpu_cores * utilization["cpu_utilization"]
            mem_used = memory_gb * utilization["memory_utilization"]
        else:
            # Powered-off nodes have full capacity available
            cpu_used = 0.0
            mem_used = 0.0

        available_cpu = cpu_cores - cpu_used
        available_memory = memory_gb - mem_used

        return NodeCandidate(
            node_id=node_id,
            power_state=power_state,
            cpu_cores=cpu_cores,
            memory_gb=memory_gb,
            idle_power_watts=power_draw,
            zone=zone,
            available_cpu_cores=available_cpu,
            available_memory_gb=available_memory,
            location=location,
            hvac_zone=hvac_zone,
        )

    def get_all_candidates(self) -> List[NodeCandidate]:
        """
        Fetch all registered nodes as NodeCandidate objects.

        Returns:
            List of NodeCandidate objects
        """
        node_ids = self.list_all_nodes()
        candidates = []

        for node_id in node_ids:
            candidate = self.get_node_candidate(node_id)
            if candidate:
                candidates.append(candidate)
            else:
                logging.warning(f"Skipping node {node_id} due to incomplete data")

        logging.info(f"Retrieved {len(candidates)} node candidates")
        return candidates

    def close(self):
        """Clean up resources."""
        # etcd3 client doesn't require explicit cleanup
        pass
