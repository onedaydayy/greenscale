"""
Node data manager for fetching node information from etcd, Kubernetes, and Prometheus.

Provides interface to retrieve node metadata, state, and current utilization.
"""

import os
import json
import logging
from typing import List, Dict, Optional
import etcd3
import requests
from kubernetes import client, config

from decision_logic import NodeCandidate


class NodeManager:
    """Manages node data fetching from etcd and Prometheus."""

    def __init__(self):
        """Initialize NodeManager with etcd, Kubernetes, and Prometheus connections."""
        # etcd connection
        etcd_endpoints = os.getenv(
            "ETCD_ENDPOINTS",
            "etcd.datastore.svc.cluster.local:2379"
        )
        host, port = self._parse_etcd_endpoint(etcd_endpoints)
        self.etcd_client = etcd3.client(host=host, port=int(port))

        # Kubernetes connection (auto-detects in-cluster vs local kubeconfig)
        try:
            config.load_incluster_config()
            logging.info("Using in-cluster Kubernetes config")
        except config.ConfigException:
            try:
                config.load_kube_config()
                logging.info("Using local kubeconfig")
            except config.ConfigException:
                logging.warning("No Kubernetes config found - k8s queries will fail")

        self.k8s_core_v1 = client.CoreV1Api()

        # Prometheus connection (optional - for actual utilization metrics)
        self.prometheus_base = os.getenv(
            "PROMETHEUS_BASE_URL",
            "http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090",
        )

        logging.info(f"NodeManager initialized: etcd={host}:{port}, k8s=ready, prom={self.prometheus_base}")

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
            node_id: Node identifier (matches node_id label in greenscale metrics)

        Returns:
            Dict with 'cpu_utilization' and 'memory_utilization' (0-1 range)
        """
        # Query CPU utilization from power-monitor greenscale metrics
        cpu_query = f'greenscale_node_cpu_utilization_ratio{{node_id="{node_id}"}}'
        cpu_util = self._query_prometheus(cpu_query)

        # Query memory utilization from power-monitor greenscale metrics (already a ratio 0-1)
        mem_query = f'greenscale_node_memory_utilization_ratio{{node_id="{node_id}"}}'
        mem_util = self._query_prometheus(mem_query)

        # CRITICAL: Log when metrics are missing or zero to detect mocked data
        if cpu_util is None:
            logging.warning(f"⚠️  METRICS MISSING: {node_id} CPU utilization returned None from Prometheus (power-monitor may not be running)")
        elif cpu_util == 0.0:
            logging.info(f"ℹ️  ZERO METRIC: {node_id} CPU utilization is exactly 0.0 (node idle or metric issue?)")

        if mem_util is None:
            logging.warning(f"⚠️  METRICS MISSING: {node_id} Memory utilization returned None from Prometheus (power-monitor may not be running)")
        elif mem_util == 0.0:
            logging.info(f"ℹ️  ZERO METRIC: {node_id} Memory utilization is exactly 0.0 (unlikely - possible metric issue?)")

        return {
            "cpu_utilization": cpu_util if cpu_util is not None else 0.0,
            "memory_utilization": mem_util if mem_util is not None else 0.0,
        }

    def _get_node_capacity_from_k8s(self, node_id: str) -> Dict[str, float]:
        """
        Query Kubernetes API for actual node capacity.

        This returns the REAL capacity k8s sees, not our registered values.
        Important because k8s reserves memory/CPU for system components.

        Args:
            node_id: Node identifier (k8s node name)

        Returns:
            Dict with 'cpu_cores' and 'memory_gb' actual capacity
        """
        try:
            node = self.k8s_core_v1.read_node(name=node_id)

            # Parse CPU capacity
            cpu_str = node.status.capacity.get('cpu', '0')
            cpu_cores = float(cpu_str)

            # Parse memory capacity (in Ki)
            mem_str = node.status.capacity.get('memory', '0')
            if mem_str.endswith('Ki'):
                mem_kb = float(mem_str[:-2])
                memory_gb = mem_kb / (1024 * 1024)
            else:
                # Fallback if format changes
                memory_gb = float(mem_str) / (1024 ** 3)

            logging.info(f"✓ K8S API capacity: {node_id} has {cpu_cores} CPU cores, {memory_gb:.3f} GB memory")
            return {
                "cpu_cores": cpu_cores,
                "memory_gb": memory_gb,
            }
        except Exception as e:
            logging.error(f"⚠️  Failed to query k8s capacity for {node_id}: {e}")
            # Return None to signal we should use etcd values as fallback
            return {
                "cpu_cores": None,
                "memory_gb": None,
            }

    def _get_node_requests_from_k8s(self, node_id: str) -> Dict[str, float]:
        """
        Query Kubernetes API for total pod resource requests on a node.

        This is more reliable than Prometheus metrics because:
        - Always available (doesn't depend on Prometheus scraping)
        - Matches Kubernetes scheduler's view of resources
        - No delay or missing data issues

        IMPORTANT: Counts pods in Running OR Pending state that are assigned to this node.
        This prevents race conditions where multiple pods get assigned before binding completes.

        Args:
            node_id: Node identifier (k8s node name)

        Returns:
            Dict with 'cpu_cores_requested' and 'memory_gb_requested'
        """
        try:
            # Query ALL pods across all namespaces (can't use field_selector for nodeName)
            # because Pending pods might not have spec.nodeName set yet
            all_pods = self.k8s_core_v1.list_pod_for_all_namespaces()

            total_cpu_millicores = 0
            total_memory_bytes = 0
            counted_pods = 0

            for pod in all_pods.items:
                # Skip pods that aren't consuming resources (Failed, Succeeded, etc.)
                if pod.status.phase not in ["Running", "Pending"]:
                    continue

                # Count pods that are assigned to this node
                # Check both spec.nodeName (set after binding) and status.nominatedNodeName (set by scheduler)
                pod_node = pod.spec.node_name
                nominated_node = getattr(pod.status, 'nominated_node_name', None)

                # Skip pods not assigned to this node
                if pod_node != node_id and nominated_node != node_id:
                    continue

                counted_pods += 1

                # Sum requests from all containers in the pod
                if pod.spec.containers:
                    for container in pod.spec.containers:
                        if container.resources and container.resources.requests:
                            # Parse CPU request (can be "100m", "1", "1.5", etc.)
                            cpu_req = container.resources.requests.get("cpu", "0")
                            if cpu_req.endswith("m"):
                                total_cpu_millicores += int(cpu_req[:-1])
                            else:
                                total_cpu_millicores += int(float(cpu_req) * 1000)

                            # Parse memory request (can be "128Mi", "1Gi", "134217728", etc.)
                            mem_req = container.resources.requests.get("memory", "0")
                            if mem_req.endswith("Ki"):
                                total_memory_bytes += int(mem_req[:-2]) * 1024
                            elif mem_req.endswith("Mi"):
                                total_memory_bytes += int(mem_req[:-2]) * 1024 * 1024
                            elif mem_req.endswith("Gi"):
                                total_memory_bytes += int(mem_req[:-2]) * 1024 * 1024 * 1024
                            else:
                                total_memory_bytes += int(mem_req)

            cpu_cores_requested = total_cpu_millicores / 1000.0
            memory_gb_requested = total_memory_bytes / (1024 ** 3)

            logging.info(
                f"✓ K8S API: {node_id} has {counted_pods} pod(s) consuming "
                f"{cpu_cores_requested:.2f} CPU cores and {memory_gb_requested:.2f} GB"
            )
            return {
                "cpu_cores_requested": cpu_cores_requested,
                "memory_gb_requested": memory_gb_requested,
            }

        except Exception as e:
            logging.warning(f"Failed to query k8s for {node_id} requests: {e}")
            # Fallback to assuming no requests
            return {
                "cpu_cores_requested": 0.0,
                "memory_gb_requested": 0.0,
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

        # Extract hardware specs from etcd
        hardware = metadata.get("hardware", {})
        cpu_cores_etcd = hardware.get("cpu_cores") or 0
        memory_gb_etcd = hardware.get("memory_gb") or 0
        power_draw = hardware.get("power_draw_idle_watts") or 0
        zone = metadata.get("zone", "unknown")
        power_state = state.get("power_state", "stopped")

        # Extract sustainability signal metadata
        location = metadata.get("location", "US")  # Country code for carbon intensity
        hvac_zone = metadata.get("hvac_zone", "default")  # HVAC zone for thermal data

        # Get ACTUAL capacity from Kubernetes (more accurate than etcd registered values)
        # Running nodes: query k8s for real capacity (accounts for system reservations)
        # Stopped nodes: use etcd values (k8s node doesn't exist when powered off)
        if power_state == "running":
            capacity = self._get_node_capacity_from_k8s(node_id)
            # Use k8s capacity if available, fallback to etcd
            cpu_cores = capacity["cpu_cores"] if capacity["cpu_cores"] is not None else cpu_cores_etcd
            memory_gb = capacity["memory_gb"] if capacity["memory_gb"] is not None else memory_gb_etcd

            # Query k8s API for actual pod requests on this node
            requests = self._get_node_requests_from_k8s(node_id)
            cpu_used = requests["cpu_cores_requested"]
            mem_used = requests["memory_gb_requested"]
        else:
            # Powered-off nodes: use etcd capacity and assume empty
            cpu_cores = cpu_cores_etcd
            memory_gb = memory_gb_etcd
            cpu_used = 0.0
            mem_used = 0.0

        available_cpu = cpu_cores - cpu_used
        available_memory = memory_gb - mem_used

        # Log if there's a discrepancy between etcd and k8s
        if power_state == "running":
            if capacity["cpu_cores"] is None:
                logging.warning(
                    f"⚠️  {node_id} using ETCD capacity (k8s query failed): "
                    f"cpu={cpu_cores_etcd}, mem={memory_gb_etcd}GB"
                )
            elif abs(cpu_cores - cpu_cores_etcd) > 0.01 or abs(memory_gb - memory_gb_etcd) > 0.01:
                logging.info(
                    f"ℹ️  {node_id} capacity mismatch: "
                    f"etcd={cpu_cores_etcd}CPU/{memory_gb_etcd}GB vs "
                    f"k8s={cpu_cores}CPU/{memory_gb:.3f}GB (using k8s values)"
                )

        # CRITICAL: Filter out cordoned or tainted nodes (being evacuated during consolidation)
        # This prevents pods from being scheduled back to nodes that are being drained
        if power_state == "running":
            try:
                node = self.k8s_core_v1.read_node(name=node_id)

                # Skip cordoned nodes (spec.unschedulable = true)
                if node.spec.unschedulable:
                    logging.info(f"⚠️  Skipping cordoned node {node_id} (being evacuated/maintained)")
                    return None

                # Skip tainted nodes with NoSchedule or NoExecute
                if node.spec.taints:
                    for taint in node.spec.taints:
                        if taint.effect in ["NoSchedule", "NoExecute"]:
                            logging.info(
                                f"⚠️  Skipping tainted node {node_id} "
                                f"(taint: {taint.key}={taint.effect})"
                            )
                            return None
            except Exception as e:
                logging.warning(f"Failed to check node schedulability for {node_id}: {e}")
                # Continue with scheduling if we can't check (fail-open for availability)

        # Still query Prometheus for actual utilization (optional - for cost function)
        # This is less critical than available resources, so failures don't block scheduling
        if power_state == "running":
            utilization = self._get_node_utilization(node_id)
            # Log utilization for debugging, but don't use it for available resource calculation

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
