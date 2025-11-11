"""Fake HVAC BMS Data Feeder Service.

This service simulates a Building Management System (BMS) that continuously
generates realistic HVAC zone thermal data and pushes it to etcd.

The sustainability_signals service will read this data via thermal_provider.py.

Features:
- Simulates multiple HVAC zones with realistic temperature/humidity patterns
- Generates time-of-day variations (warmer during day, cooler at night)
- Simulates cooling system responses
- Adds random fluctuations for realism
- Pushes data to etcd every 30 seconds
- Exposes Prometheus metrics for monitoring
"""

import os
import time
import json
import logging
import random
from datetime import datetime
from typing import Dict, List

import etcd3
from prometheus_client import Counter, Gauge, start_http_server


class HVACZoneSimulator:
    """Simulates a single HVAC zone with realistic thermal behavior."""

    def __init__(
        self,
        zone_id: str,
        base_temperature_c: float = 22.0,
        base_humidity_percent: float = 45.0,
        energy_consumption_kwh: float = 5.0,
    ):
        """Initialize HVAC zone simulator.

        Args:
            zone_id: Unique zone identifier (e.g., 'z0', 'datacenter-A-row-1')
            base_temperature_c: Target temperature in Celsius
            base_humidity_percent: Target humidity percentage
            energy_consumption_kwh: Base energy consumption in kWh
        """
        self.zone_id = zone_id
        self.base_temperature_c = base_temperature_c
        self.base_humidity_percent = base_humidity_percent
        self.energy_consumption_kwh = energy_consumption_kwh

        # Current state (starts at base values)
        self.current_temperature = base_temperature_c
        self.current_humidity = base_humidity_percent
        self.current_energy = energy_consumption_kwh

        # Simulation parameters
        self.temperature_drift = 0.0  # Gradual drift from base
        self.humidity_drift = 0.0

        logging.info(
            f"Initialized HVAC zone '{zone_id}': "
            f"{base_temperature_c}°C, {base_humidity_percent}% humidity"
        )

    def update(self) -> Dict:
        """Update zone state with realistic variations.

        Returns:
            Dictionary with current zone data
        """
        # Time-of-day effect (warmer during day, cooler at night)
        hour = datetime.now().hour
        time_of_day_effect = self._calculate_time_of_day_effect(hour)

        # Gradual drift (simulates load changes)
        self.temperature_drift += random.uniform(-0.1, 0.1)
        self.temperature_drift = max(-2.0, min(2.0, self.temperature_drift))

        self.humidity_drift += random.uniform(-0.5, 0.5)
        self.humidity_drift = max(-5.0, min(5.0, self.humidity_drift))

        # Calculate current values
        self.current_temperature = (
            self.base_temperature_c
            + time_of_day_effect
            + self.temperature_drift
            + random.uniform(-0.5, 0.5)  # Random fluctuation
        )

        self.current_humidity = (
            self.base_humidity_percent
            + self.humidity_drift
            + random.uniform(-2.0, 2.0)  # Random fluctuation
        )

        # Energy consumption varies with cooling load
        cooling_load = abs(self.current_temperature - self.base_temperature_c)
        self.current_energy = self.energy_consumption_kwh * (
            1.0 + cooling_load * 0.1 + random.uniform(-0.1, 0.1)
        )

        # Clamp to realistic ranges
        self.current_temperature = max(15.0, min(30.0, self.current_temperature))
        self.current_humidity = max(30.0, min(60.0, self.current_humidity))
        self.current_energy = max(1.0, min(20.0, self.current_energy))

        return {
            "zone_id": self.zone_id,
            "base_temperature_c": self.base_temperature_c,
            "base_humidity_percent": self.base_humidity_percent,
            "energy_consumption_kwh": round(self.current_energy, 2),
            "temperature_variance": 2.0,
            "humidity_variance": 5.0,
            "current_temperature_c": round(self.current_temperature, 1),
            "current_humidity_percent": round(self.current_humidity, 1),
            "last_updated": datetime.now().isoformat(),
        }

    def _calculate_time_of_day_effect(self, hour: int) -> float:
        """Calculate temperature effect based on time of day.

        Args:
            hour: Hour of day (0-23)

        Returns:
            Temperature adjustment in Celsius
        """
        # Warmer during business hours (9am-6pm), cooler at night
        if 9 <= hour <= 18:
            # Peak warmth at 2pm (14:00)
            return 1.5 * (1.0 - abs(hour - 14) / 5.0)
        elif 0 <= hour <= 6:
            # Coolest at 4am
            return -1.0 * (1.0 - abs(hour - 4) / 3.0)
        else:
            # Transition periods
            return 0.0


class BMSDataFeeder:
    """Building Management System data feeder.

    Continuously generates and pushes HVAC zone data to etcd.
    """

    ETCD_HVAC_PREFIX = "/greenscale/hvac_zones"

    # Prometheus metrics
    UPDATES_TOTAL = Counter(
        "bms_feeder_updates_total",
        "Total number of zone updates",
        ["zone"],
    )
    UPDATE_ERRORS = Counter(
        "bms_feeder_update_errors_total",
        "Total number of update errors",
        ["zone"],
    )
    ZONE_TEMPERATURE = Gauge(
        "bms_feeder_zone_temperature_celsius",
        "Current zone temperature",
        ["zone"],
    )
    ZONE_HUMIDITY = Gauge(
        "bms_feeder_zone_humidity_percent",
        "Current zone humidity",
        ["zone"],
    )
    ZONE_ENERGY = Gauge(
        "bms_feeder_zone_energy_kwh",
        "Current zone energy consumption",
        ["zone"],
    )

    def __init__(self, etcd_client, update_interval_seconds: int = 30):
        """Initialize BMS data feeder.

        Args:
            etcd_client: Connected etcd3 client
            update_interval_seconds: How often to update zone data
        """
        self.etcd_client = etcd_client
        self.update_interval = update_interval_seconds
        self.zones: List[HVACZoneSimulator] = []

        logging.info(
            f"BMSDataFeeder initialized (update interval: {update_interval_seconds}s)"
        )

    def add_zone(
        self,
        zone_id: str,
        base_temperature_c: float = 22.0,
        base_humidity_percent: float = 45.0,
        energy_consumption_kwh: float = 5.0,
    ):
        """Add a new HVAC zone to simulate.

        Args:
            zone_id: Unique zone identifier
            base_temperature_c: Target temperature
            base_humidity_percent: Target humidity
            energy_consumption_kwh: Base energy consumption
        """
        zone = HVACZoneSimulator(
            zone_id=zone_id,
            base_temperature_c=base_temperature_c,
            base_humidity_percent=base_humidity_percent,
            energy_consumption_kwh=energy_consumption_kwh,
        )
        self.zones.append(zone)
        logging.info(f"Added HVAC zone: {zone_id}")

    def _push_zone_data(self, zone_data: Dict) -> bool:
        """Push zone data to etcd.

        Args:
            zone_data: Zone configuration dictionary

        Returns:
            True if successful, False otherwise
        """
        try:
            zone_id = zone_data["zone_id"]
            key = f"{self.ETCD_HVAC_PREFIX}/{zone_id}"
            value = json.dumps(zone_data)

            self.etcd_client.put(key, value)

            # Update Prometheus metrics
            self.UPDATES_TOTAL.labels(zone=zone_id).inc()
            self.ZONE_TEMPERATURE.labels(zone=zone_id).set(
                zone_data["current_temperature_c"]
            )
            self.ZONE_HUMIDITY.labels(zone=zone_id).set(
                zone_data["current_humidity_percent"]
            )
            self.ZONE_ENERGY.labels(zone=zone_id).set(
                zone_data["energy_consumption_kwh"]
            )

            logging.debug(
                f"Pushed data for zone '{zone_id}': "
                f"{zone_data['current_temperature_c']}°C, "
                f"{zone_data['current_humidity_percent']}% humidity"
            )
            return True

        except Exception as e:
            logging.error(f"Failed to push zone data for '{zone_id}': {e}")
            self.UPDATE_ERRORS.labels(zone=zone_id).inc()
            return False

    def run(self):
        """Run the BMS data feeder loop.

        Continuously updates and pushes zone data to etcd.
        """
        logging.info(f"Starting BMS data feeder for {len(self.zones)} zones")
        logging.info(f"Update interval: {self.update_interval} seconds")

        iteration = 0
        while True:
            try:
                iteration += 1
                logging.info(f"\n=== Update cycle {iteration} ===")

                # Update all zones
                for zone in self.zones:
                    zone_data = zone.update()
                    self._push_zone_data(zone_data)

                    logging.info(
                        f"Zone {zone.zone_id}: "
                        f"{zone_data['current_temperature_c']}°C, "
                        f"{zone_data['current_humidity_percent']}% humidity, "
                        f"{zone_data['energy_consumption_kwh']} kWh"
                    )

                # Wait for next update
                time.sleep(self.update_interval)

            except KeyboardInterrupt:
                logging.info("\nShutting down BMS data feeder...")
                break
            except Exception as e:
                logging.error(f"Error in BMS data feeder loop: {e}")
                time.sleep(5)  # Wait before retrying


def main():
    """Main entry point for BMS data feeder service."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
    )

    # Start Prometheus metrics server
    metrics_port = int(os.getenv("METRICS_PORT", "9002"))
    start_http_server(metrics_port)
    logging.info(f"BMS Data Feeder metrics server on :{metrics_port}")

    # Connect to etcd
    etcd_endpoints = os.getenv("ETCD_ENDPOINTS", "localhost:2379")
    if ":" in etcd_endpoints:
        host, port_str = etcd_endpoints.split(":", 1)
        port = int(port_str)
    else:
        host = etcd_endpoints
        port = 2379

    logging.info(f"Connecting to etcd at {host}:{port}")
    try:
        etcd_client = etcd3.client(host=host, port=port)
        etcd_client.get("/_health_check")  # Test connection
        logging.info(f"Successfully connected to etcd at {host}:{port}")
    except Exception as e:
        logging.warning(f"Failed to connect to etcd: {e}")
        logging.warning("Running in MOCK MODE - data will not be persisted")
        
        # Create a mock etcd client
        class MockEtcdClient:
            def put(self, key, value):
                logging.debug(f"[MOCK] Would write to etcd: {key}")
            def get(self, key):
                return None, None
        
        etcd_client = MockEtcdClient()

    # Initialize BMS data feeder
    update_interval = int(os.getenv("UPDATE_INTERVAL_SECONDS", "30"))
    feeder = BMSDataFeeder(etcd_client, update_interval_seconds=update_interval)

    # Add HVAC zones (customize as needed)
    # Zone 0: Optimal conditions
    feeder.add_zone(
        zone_id="z0",
        base_temperature_c=22.0,
        base_humidity_percent=45.0,
        energy_consumption_kwh=5.0,
    )

    # Zone 1: Slightly warmer
    feeder.add_zone(
        zone_id="z1",
        base_temperature_c=24.0,
        base_humidity_percent=50.0,
        energy_consumption_kwh=5.5,
    )

    # Zone 2: Cooler zone
    feeder.add_zone(
        zone_id="z2",
        base_temperature_c=21.0,
        base_humidity_percent=42.0,
        energy_consumption_kwh=4.8,
    )

    # Zone 3: Hot zone (needs consolidation avoidance)
    feeder.add_zone(
        zone_id="z3",
        base_temperature_c=26.0,
        base_humidity_percent=55.0,
        energy_consumption_kwh=6.5,
    )

    # Zone 4: Cold zone (good for consolidation)
    feeder.add_zone(
        zone_id="z4",
        base_temperature_c=20.0,
        base_humidity_percent=40.0,
        energy_consumption_kwh=4.5,
    )

    logging.info("\n" + "=" * 60)
    logging.info("BMS Data Feeder Service Started")
    logging.info("=" * 60)
    logging.info(f"Simulating {len(feeder.zones)} HVAC zones:")
    for zone in feeder.zones:
        logging.info(
            f"  - {zone.zone_id}: {zone.base_temperature_c}°C, "
            f"{zone.base_humidity_percent}% humidity"
        )
    logging.info(f"Update interval: {update_interval} seconds")
    logging.info(f"Metrics: http://localhost:{metrics_port}/metrics")
    logging.info("=" * 60 + "\n")

    # Run the feeder
    feeder.run()


if __name__ == "__main__":
    main()

