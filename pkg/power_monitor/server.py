#!/usr/bin/env python3
"""
GreenScale Power Monitor Service

Monitors node power consumption based on REAL metrics from Prometheus
and node metadata from etcd.

NO HARDCODED VALUES - all data sourced from:
- Prometheus node_exporter (CPU/memory utilization)
- etcd (node hardware metadata: TDP, idle/max power)

Architecture:
    Prometheus (node_exporter) → Power Monitor → Prometheus (metrics export)
                                       ↑
                                    etcd (metadata)
"""

import time
import logging
import os
import sys
from prometheus_client import start_http_server, Gauge, Counter

# Import our modules
from prometheus_query import PrometheusClient
from etcd_client import EtcdNodeMetadataClient
from sustainability_client import SustainabilitySignalsClient
from power_calculator import (
    calculate_power_consumption,
    calculate_energy_consumption,
    calculate_carbon_emissions
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

# Environment variables
PROMETHEUS_URL = os.getenv('PROMETHEUS_BASE_URL', 'http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090')
ETCD_ENDPOINTS = os.getenv('ETCD_ENDPOINTS', 'etcd.datastore.svc.cluster.local:2379')
SUSTAINABILITY_SIGNALS_ADDR = os.getenv('SUSTAINABILITY_SIGNALS_ADDR', 'sustainability-signals.greenscale.svc.cluster.local:50053')
METRICS_PORT = int(os.getenv('METRICS_PORT', '9003'))
UPDATE_INTERVAL = int(os.getenv('UPDATE_INTERVAL_SECONDS', '30'))
DEFAULT_CARBON_INTENSITY = float(os.getenv('DEFAULT_CARBON_INTENSITY', '300.0'))  # gCO2/kWh fallback if sustainability_signals unavailable

# Prometheus metrics
# Real-time power consumption
node_power_consumption_watts = Gauge(
    'greenscale_node_power_consumption_watts',
    'Real-time power consumption based on actual CPU utilization',
    ['node_id', 'zone', 'hvac_zone']
)

node_cpu_power_watts = Gauge(
    'greenscale_node_cpu_power_watts',
    'CPU power consumption component',
    ['node_id']
)

node_memory_power_watts = Gauge(
    'greenscale_node_memory_power_watts',
    'Memory power consumption component (static)',
    ['node_id']
)

node_cpu_utilization = Gauge(
    'greenscale_node_cpu_utilization_ratio',
    'Current CPU utilization ratio (0-1) from node_exporter',
    ['node_id']
)

node_memory_utilization = Gauge(
    'greenscale_node_memory_utilization_ratio',
    'Current memory utilization ratio (0-1) from node_exporter',
    ['node_id']
)

# Cumulative energy consumption
node_energy_consumption_kwh = Counter(
    'greenscale_node_energy_consumption_kwh_total',
    'Cumulative energy consumption since service start',
    ['node_id']
)

# Cumulative carbon emissions
node_carbon_emissions_gco2 = Counter(
    'greenscale_node_carbon_emissions_gco2_total',
    'Cumulative carbon emissions since service start',
    ['node_id', 'location']
)

# Cluster-wide metrics
cluster_power_total_watts = Gauge(
    'greenscale_cluster_power_total_watts',
    'Total cluster power consumption',
    ['cluster']
)

cluster_energy_consumption_kwh = Counter(
    'greenscale_cluster_energy_consumption_kwh_total',
    'Total cluster energy consumption since service start',
    ['cluster']
)

# Service health metrics
power_monitor_errors_total = Counter(
    'greenscale_power_monitor_errors_total',
    'Total errors encountered by power monitor',
    ['error_type']
)

power_monitor_nodes_monitored = Gauge(
    'greenscale_power_monitor_nodes_monitored',
    'Number of nodes currently being monitored',
    []
)


def main():
    """Main monitoring loop."""
    logger.info("=" * 60)
    logger.info("GreenScale Power Monitor Service Starting")
    logger.info("=" * 60)
    logger.info(f"Prometheus URL: {PROMETHEUS_URL}")
    logger.info(f"etcd endpoints: {ETCD_ENDPOINTS}")
    logger.info(f"Sustainability Signals: {SUSTAINABILITY_SIGNALS_ADDR}")
    logger.info(f"Metrics port: {METRICS_PORT}")
    logger.info(f"Update interval: {UPDATE_INTERVAL}s")
    logger.info(f"Default carbon intensity (fallback): {DEFAULT_CARBON_INTENSITY} gCO2/kWh")
    logger.info("=" * 60)

    # Initialize clients
    try:
        logger.info("Initializing Prometheus client...")
        prom_client = PrometheusClient(PROMETHEUS_URL)

        logger.info("Initializing etcd client...")
        etcd_client = EtcdNodeMetadataClient(ETCD_ENDPOINTS)

        logger.info("Initializing sustainability signals client...")
        sustainability_client = SustainabilitySignalsClient(SUSTAINABILITY_SIGNALS_ADDR)

        logger.info("✓ All clients initialized successfully")
    except Exception as e:
        logger.error(f"Failed to initialize clients: {e}")
        power_monitor_errors_total.labels(error_type='initialization').inc()
        sys.exit(1)

    # Start Prometheus metrics server
    try:
        start_http_server(METRICS_PORT)
        logger.info(f"📊 Prometheus metrics server started on port {METRICS_PORT}")
        logger.info(f"📊 Metrics endpoint: http://0.0.0.0:{METRICS_PORT}/metrics")
    except Exception as e:
        logger.error(f"Failed to start metrics server: {e}")
        sys.exit(1)

    logger.info("=" * 60)
    logger.info("Starting monitoring loop...")
    logger.info("=" * 60)

    # Main monitoring loop
    while True:
        try:
            # Fetch all registered nodes from etcd
            nodes_metadata = etcd_client.get_all_nodes_metadata()
            node_count = len(nodes_metadata)

            if node_count == 0:
                logger.warning("No nodes registered in etcd yet, waiting...")
                power_monitor_nodes_monitored.set(0)
                time.sleep(UPDATE_INTERVAL)
                continue

            logger.info(f"Processing {node_count} registered nodes...")
            power_monitor_nodes_monitored.set(node_count)

            cluster_power_total = 0.0
            successful_nodes = 0

            for node_id, node_metadata in nodes_metadata.items():
                try:
                    # Get current utilization metrics from Prometheus
                    metrics = prom_client.get_node_metrics(node_id)
                    cpu_util = metrics['cpu']
                    mem_util = metrics['memory']

                    if cpu_util is None or mem_util is None:
                        logger.warning(f"⚠️  {node_id}: No metrics from Prometheus (node_exporter may not be running)")
                        power_monitor_errors_total.labels(error_type='missing_metrics').inc()
                        continue

                    # Update utilization gauges
                    node_cpu_utilization.labels(node_id=node_id).set(cpu_util)
                    node_memory_utilization.labels(node_id=node_id).set(mem_util)

                    # Calculate power consumption
                    power_result = calculate_power_consumption(
                        cpu_utilization=cpu_util,
                        memory_utilization=mem_util,
                        power_idle_watts=node_metadata['power_idle_watts'],
                        power_max_watts=node_metadata['power_max_watts'],
                        memory_gb=node_metadata['memory_gb']
                    )

                    # Update power consumption gauges
                    node_power_consumption_watts.labels(
                        node_id=node_id,
                        zone=node_metadata['zone'],
                        hvac_zone=node_metadata['hvac_zone']
                    ).set(power_result['power_total_watts'])

                    node_cpu_power_watts.labels(node_id=node_id).set(
                        power_result['power_cpu_watts']
                    )

                    node_memory_power_watts.labels(node_id=node_id).set(
                        power_result['power_memory_watts']
                    )

                    # Calculate energy consumption over this interval
                    energy_kwh = calculate_energy_consumption(
                        power_watts=power_result['power_total_watts'],
                        interval_seconds=UPDATE_INTERVAL
                    )

                    node_energy_consumption_kwh.labels(node_id=node_id).inc(energy_kwh)

                    # Calculate carbon emissions using location-specific carbon intensity
                    location = node_metadata['location']
                    carbon_intensity = sustainability_client.get_carbon_intensity(location)

                    # Fallback to default if sustainability_signals unavailable
                    if carbon_intensity is None:
                        carbon_intensity = DEFAULT_CARBON_INTENSITY
                        logger.debug(f"Using default carbon intensity for {location}")

                    carbon_gco2 = calculate_carbon_emissions(
                        energy_kwh=energy_kwh,
                        carbon_intensity_gco2_per_kwh=carbon_intensity
                    )

                    node_carbon_emissions_gco2.labels(
                        node_id=node_id,
                        location=location
                    ).inc(carbon_gco2)

                    # Accumulate cluster total
                    cluster_power_total += power_result['power_total_watts']
                    successful_nodes += 1

                    logger.info(
                        f"✅ {node_id:15s} | CPU={cpu_util:5.1%} | MEM={mem_util:5.1%} | "
                        f"Power={power_result['power_total_watts']:6.1f}W "
                        f"(CPU:{power_result['power_cpu_watts']:5.1f}W + MEM:{power_result['power_memory_watts']:4.1f}W) | "
                        f"Energy={energy_kwh:.6f}kWh"
                    )

                except Exception as e:
                    logger.error(f"❌ {node_id}: Error processing node: {e}")
                    power_monitor_errors_total.labels(error_type='node_processing').inc()
                    continue

            # Update cluster-wide metrics
            if successful_nodes > 0:
                cluster_power_total_watts.labels(cluster='k3s').set(cluster_power_total)

                cluster_energy_kwh = calculate_energy_consumption(
                    cluster_power_total, UPDATE_INTERVAL
                )
                cluster_energy_consumption_kwh.labels(cluster='k3s').inc(cluster_energy_kwh)

                logger.info("=" * 60)
                logger.info(f"🔌 Cluster Total: {cluster_power_total:.1f}W | {successful_nodes}/{node_count} nodes monitored")
                logger.info("=" * 60)
            else:
                logger.warning("No nodes successfully monitored this cycle")

        except Exception as e:
            logger.error(f"Error in monitoring loop: {e}", exc_info=True)
            power_monitor_errors_total.labels(error_type='loop_error').inc()

        # Sleep until next update
        time.sleep(UPDATE_INTERVAL)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        logger.info("\n👋 Shutting down gracefully...")
        sys.exit(0)
    except Exception as e:
        logger.error(f"Fatal error: {e}", exc_info=True)
        sys.exit(1)
