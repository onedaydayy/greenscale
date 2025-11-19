#!/usr/bin/env python3
"""
GreenScale Prometheus Exporter - DEPRECATED / LEGACY CODE

⚠️ THIS SERVICE IS NO LONGER USED ⚠️

All functionality has been replaced by production services:
- Node metrics (power state, consumption, CPU, memory) → power_management_service
- HVAC thermal data → bms_data_feeder  
- Carbon intensity & total energy → sustainability_signals

This file is kept for reference only. The metrics it exposes are duplicate/mock data.
Do not deploy or scrape this service in production.

HISTORICAL PURPOSE: Mock exporter for early development/demos
"""

import time
import random
import logging
from prometheus_client import start_http_server, Gauge, Counter, Histogram
import requests

# ================== HVAC Zone Metrics ==================
hvac_temperature = Gauge(
    'greenscale_hvac_temperature_celsius',
    'Current temperature in HVAC zone',
    ['zone_id', 'location']
)

hvac_humidity = Gauge(
    'greenscale_hvac_humidity_percent',
    'Current humidity percentage in HVAC zone',
    ['zone_id', 'location']
)

hvac_energy = Gauge(
    'greenscale_hvac_energy_consumption_kwh',
    'Energy consumption of HVAC system',
    ['zone_id', 'location']
)

hvac_cooling_efficiency = Gauge(
    'greenscale_hvac_cooling_efficiency',
    'HVAC cooling efficiency ratio',
    ['zone_id']
)

# ================== Power Management Node Metrics ==================
node_power_state = Gauge(
    'greenscale_node_power_state',
    'Node power state (0=off, 1=on, 2=standby)',
    ['node_id', 'zone', 'vm_name']
)

node_power_consumption = Gauge(
    'greenscale_node_power_consumption_watts',
    'Current power consumption in watts',
    ['node_id', 'zone']
)

node_cpu_cores = Gauge(
    'greenscale_node_cpu_cores_total',
    'Total CPU cores available',
    ['node_id']
)

node_memory_gb = Gauge(
    'greenscale_node_memory_gb_total',
    'Total memory in GB',
    ['node_id']
)

node_utilization_cpu = Gauge(
    'greenscale_node_cpu_utilization_percent',
    'CPU utilization percentage',
    ['node_id', 'zone']
)

node_utilization_memory = Gauge(
    'greenscale_node_memory_utilization_percent',
    'Memory utilization percentage',
    ['node_id', 'zone']
)

# ================== Environmental Metrics ==================
carbon_intensity = Gauge(
    'greenscale_carbon_intensity_gco2_kwh',
    'Current carbon intensity in gCO2/kWh',
    ['location', 'provider']
)

total_energy_consumption = Gauge(
    'greenscale_total_energy_consumption_kwh',
    'Total cluster energy consumption',
    ['cluster']
)

energy_savings = Counter(
    'greenscale_energy_savings_kwh_total',
    'Total energy saved through consolidation',
    ['strategy']
)

# ================== Sample Data Configurations ==================
HVAC_ZONES = [
    {
        "zone_id": "datacenter-a-cold-aisle",
        "location": "SG",
        "base_temp": 18.0,
        "base_humidity": 40.0,
        "energy": 8.5,
        "temp_variance": 1.5,
        "humidity_variance": 3.0,
    },
    {
        "zone_id": "datacenter-a-hot-aisle",
        "location": "SG",
        "base_temp": 28.0,
        "base_humidity": 35.0,
        "energy": 4.2,
        "temp_variance": 2.5,
        "humidity_variance": 5.0,
    },
    {
        "zone_id": "datacenter-b-zone-1",
        "location": "SG",
        "base_temp": 22.0,
        "base_humidity": 45.0,
        "energy": 6.0,
        "temp_variance": 2.0,
        "humidity_variance": 4.0,
    },
    {
        "zone_id": "datacenter-b-zone-2",
        "location": "SG",
        "base_temp": 21.0,
        "base_humidity": 42.0,
        "energy": 5.8,
        "temp_variance": 2.0,
        "humidity_variance": 4.0,
    },
    {
        "zone_id": "edge-server-room",
        "location": "SG",
        "base_temp": 24.0,
        "base_humidity": 48.0,
        "energy": 3.5,
        "temp_variance": 3.0,
        "humidity_variance": 6.0,
    },
]

NODES = [
    {
        "node_id": "k3s-master",
        "vm_name": "k3s-master",
        "zone": "datacenter-a",
        "cpu_cores": 2,
        "memory_gb": 2,
        "power_watts": 50,
        "state": 1,  # On
    },
    {
        "node_id": "k3s-agent1",
        "vm_name": "k3s-agent1",
        "zone": "datacenter-b",
        "cpu_cores": 1,
        "memory_gb": 1,
        "power_watts": 25,
        "state": 1,  # On
    },
    {
        "node_id": "k3s-agent2",
        "vm_name": "k3s-agent2",
        "zone": "datacenter-b",
        "cpu_cores": 4,
        "memory_gb": 4,
        "power_watts": 80,
        "state": 1,  # On
    },
]


def update_hvac_metrics():
    """Update HVAC zone metrics with realistic variations"""
    for zone in HVAC_ZONES:
        # Add realistic variations
        temp = zone["base_temp"] + random.uniform(-zone["temp_variance"], zone["temp_variance"])
        humidity = zone["base_humidity"] + random.uniform(-zone["humidity_variance"], zone["humidity_variance"])
        energy = zone["energy"] * (1 + random.uniform(-0.1, 0.1))  # ±10% variation
        
        # Calculate cooling efficiency based on temperature differential
        efficiency = min(1.0, max(0.5, 1.0 - (temp - 18) / 20))  # Better efficiency at lower temps
        
        # Update metrics
        hvac_temperature.labels(zone_id=zone["zone_id"], location=zone["location"]).set(temp)
        hvac_humidity.labels(zone_id=zone["zone_id"], location=zone["location"]).set(humidity)
        hvac_energy.labels(zone_id=zone["zone_id"], location=zone["location"]).set(energy)
        hvac_cooling_efficiency.labels(zone_id=zone["zone_id"]).set(efficiency)


def update_node_metrics():
    """Update node power management metrics"""
    for node in NODES:
        # Simulate varying utilization
        cpu_util = random.uniform(10, 90)  # 10-90% CPU
        mem_util = random.uniform(30, 80)  # 30-80% Memory
        
        # Power consumption varies with utilization
        power = node["power_watts"] * (0.5 + 0.5 * (cpu_util / 100))
        
        # Update metrics
        node_power_state.labels(
            node_id=node["node_id"], 
            zone=node["zone"], 
            vm_name=node["vm_name"]
        ).set(node["state"])
        
        node_power_consumption.labels(
            node_id=node["node_id"], 
            zone=node["zone"]
        ).set(power)
        
        node_cpu_cores.labels(node_id=node["node_id"]).set(node["cpu_cores"])
        node_memory_gb.labels(node_id=node["node_id"]).set(node["memory_gb"])
        
        node_utilization_cpu.labels(
            node_id=node["node_id"], 
            zone=node["zone"]
        ).set(cpu_util)
        
        node_utilization_memory.labels(
            node_id=node["node_id"], 
            zone=node["zone"]
        ).set(mem_util)


def update_environmental_metrics():
    """Update environmental and carbon metrics"""
    # Simulate carbon intensity (varies throughout day)
    hour = time.localtime().tm_hour
    base_carbon = 150 + 100 * abs(12 - hour) / 12  # Peak at noon
    carbon = base_carbon + random.uniform(-20, 20)
    
    carbon_intensity.labels(location="SG", provider="WattTime").set(carbon)
    
    # Calculate total energy
    total_energy = sum(node["power_watts"] for node in NODES if node["state"] == 1) / 1000
    total_energy_consumption.labels(cluster="k3s").set(total_energy)
    
    # Simulate energy savings
    if random.random() > 0.7:  # 30% chance of consolidation event
        savings = random.uniform(0.5, 2.0)
        energy_savings.labels(strategy="consolidation").inc(savings)


def main():
    """Main exporter loop"""
    logging.basicConfig(level=logging.INFO)
    logging.info("Starting GreenScale Prometheus Exporter on port 9100")
    
    # Start HTTP server for Prometheus
    start_http_server(9100)
    
    # Update metrics every 10 seconds
    while True:
        try:
            update_hvac_metrics()
            update_node_metrics()
            update_environmental_metrics()
            logging.debug("Metrics updated")
        except Exception as e:
            logging.error(f"Error updating metrics: {e}")
        
        time.sleep(10)


if __name__ == "__main__":
    main()
