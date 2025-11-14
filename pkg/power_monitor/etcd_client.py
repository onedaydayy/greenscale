#!/usr/bin/env python3
"""
etcd client for fetching node hardware metadata.
Reads node specifications from power_management_service's etcd storage.
"""

import json
import logging
from typing import Dict, List, Optional
import etcd3

logger = logging.getLogger(__name__)


class EtcdNodeMetadataClient:
    """Client for fetching node hardware metadata from etcd."""

    def __init__(self, etcd_endpoints: str):
        """
        Initialize etcd client.

        Args:
            etcd_endpoints: etcd server address (e.g., "localhost:2379" or "etcd:2379")
        """
        # Parse etcd endpoint
        if '://' in etcd_endpoints:
            # Remove protocol if present
            etcd_endpoints = etcd_endpoints.split('://')[-1]

        # Split host:port
        parts = etcd_endpoints.split(':')
        self.host = parts[0] if parts else 'localhost'
        self.port = int(parts[1]) if len(parts) > 1 else 2379

        logger.info(f"Connecting to etcd at {self.host}:{self.port}")
        self.client = etcd3.client(host=self.host, port=self.port)

    def list_nodes(self) -> List[str]:
        """
        List all registered node IDs in etcd.

        Returns:
            List of node IDs (e.g., ['k3s-master', 'k3s-agent1', 'k3s-agent2'])
        """
        try:
            # Prefix for all node data: /greenscale/nodes/
            prefix = '/greenscale/nodes/'

            # Get all keys under this prefix
            node_ids = set()
            for value, metadata in self.client.get_prefix(prefix):
                # Extract node_id from key like: /greenscale/nodes/{node_id}/metadata
                key = metadata.key.decode('utf-8')
                if key.startswith(prefix):
                    # Split: /greenscale/nodes/k3s-master/metadata -> ['', 'greenscale', 'nodes', 'k3s-master', 'metadata']
                    parts = key.split('/')
                    if len(parts) >= 4:
                        node_id = parts[3]
                        node_ids.add(node_id)

            return sorted(list(node_ids))

        except Exception as e:
            logger.error(f"Failed to list nodes from etcd: {e}")
            return []

    def get_node_metadata(self, node_id: str) -> Optional[Dict]:
        """
        Get hardware metadata for a specific node.

        Args:
            node_id: Node identifier (e.g., "k3s-master")

        Returns:
            Dictionary with node metadata including hardware specs, or None if not found
        """
        try:
            # Key format: /greenscale/nodes/{node_id}/metadata
            key = f'/greenscale/nodes/{node_id}/metadata'

            value, _ = self.client.get(key)
            if value is None:
                logger.warning(f"No metadata found for node {node_id}")
                return None

            # Parse JSON metadata
            metadata = json.loads(value.decode('utf-8'))

            # Extract relevant fields
            hardware = metadata.get('hardware', {})

            # Build standardized metadata dict
            node_metadata = {
                'node_id': node_id,
                'zone': metadata.get('zone', 'unknown'),
                'location': metadata.get('location', 'US'),
                'hvac_zone': metadata.get('hvac_zone', 'default'),
                'cpu_cores': hardware.get('cpu_cores', 1),
                'cpu_model': hardware.get('cpu_model', 'Unknown CPU'),
                'cpu_tdp_watts': hardware.get('cpu_tdp_watts', 65),
                'memory_gb': hardware.get('memory_gb', 1),
                'power_idle_watts': hardware.get('power_draw_idle_watts', 30),
                'power_max_watts': hardware.get('power_draw_max_watts', 100),
            }

            # Backward compatibility: if old schema used power_draw_watts
            if 'power_draw_idle_watts' not in hardware and 'power_draw_watts' in hardware:
                # Estimate: idle = 50% of static power, max = 120% of static power
                static_power = hardware['power_draw_watts']
                node_metadata['power_idle_watts'] = int(static_power * 0.5)
                node_metadata['power_max_watts'] = int(static_power * 1.2)
                logger.warning(f"Node {node_id} using deprecated power_draw_watts, estimated idle/max")

            return node_metadata

        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse metadata JSON for {node_id}: {e}")
            return None
        except Exception as e:
            logger.error(f"Failed to get metadata for {node_id}: {e}")
            return None

    def get_all_nodes_metadata(self) -> Dict[str, Dict]:
        """
        Get metadata for all registered nodes.

        Returns:
            Dictionary mapping node_id to metadata dict
        """
        nodes_metadata = {}
        node_ids = self.list_nodes()

        for node_id in node_ids:
            metadata = self.get_node_metadata(node_id)
            if metadata:
                nodes_metadata[node_id] = metadata

        return nodes_metadata
