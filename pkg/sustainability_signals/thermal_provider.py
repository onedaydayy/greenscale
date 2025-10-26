"""Thermal Data Provider for Sustainability Signals Service.

This module provides HVAC zone thermal data (temperature, humidity, energy consumption)
from etcd storage with realistic simulation of variations.
"""
import json
import logging
import random
from datetime import datetime
from typing import Optional, Dict

import etcd3


class ThermalData:
    """Data class for HVAC zone thermal information."""

    def __init__(
        self,
        temperature_c: float,
        humidity_percent: float,
        energy_consumption_kwh: float,
        zone: str,
        source: str,
    ):
        self.temperature_c = temperature_c
        self.humidity_percent = humidity_percent
        self.energy_consumption_kwh = energy_consumption_kwh
        self.zone = zone
        self.source = source


class HVACZoneConfig:
    """Configuration for an HVAC zone."""

    def __init__(
        self,
        zone_id: str,
        base_temperature_c: float,
        base_humidity_percent: float,
        energy_consumption_kwh: float,
        temperature_variance: float = 2.0,
        humidity_variance: float = 5.0,
    ):
        self.zone_id = zone_id
        self.base_temperature_c = base_temperature_c
        self.base_humidity_percent = base_humidity_percent
        self.energy_consumption_kwh = energy_consumption_kwh
        self.temperature_variance = temperature_variance
        self.humidity_variance = humidity_variance

    def to_dict(self) -> Dict:
        """Convert to dictionary for etcd storage."""
        return {
            "zone_id": self.zone_id,
            "base_temperature_c": self.base_temperature_c,
            "base_humidity_percent": self.base_humidity_percent,
            "energy_consumption_kwh": self.energy_consumption_kwh,
            "temperature_variance": self.temperature_variance,
            "humidity_variance": self.humidity_variance,
        }

    @classmethod
    def from_dict(cls, data: Dict) -> "HVACZoneConfig":
        """Create from dictionary."""
        return cls(
            zone_id=data["zone_id"],
            base_temperature_c=data["base_temperature_c"],
            base_humidity_percent=data["base_humidity_percent"],
            energy_consumption_kwh=data["energy_consumption_kwh"],
            temperature_variance=data.get("temperature_variance", 2.0),
            humidity_variance=data.get("humidity_variance", 5.0),
        )


class EtcdThermalProvider:
    """Provider for HVAC zone thermal data from etcd.

    Features:
    - Reads zone configurations from etcd
    - Simulates realistic temperature/humidity variations
    - Provides energy consumption data per zone
    - Fallback to default values if zone not found
    """

    ETCD_HVAC_PREFIX = "/greenscale/hvac_zones"

    # Default fallback configuration
    DEFAULT_CONFIG = HVACZoneConfig(
        zone_id="default",
        base_temperature_c=22.0,
        base_humidity_percent=45.0,
        energy_consumption_kwh=5.0,
    )

    def __init__(self, etcd_client):
        """Initialize the thermal data provider.

        Args:
            etcd_client: Connected etcd3 client instance
        """
        self.etcd_client = etcd_client
        logging.info("EtcdThermalProvider initialized")

    def get_thermal_data(self, zone: str) -> ThermalData:
        """Get thermal data for an HVAC zone.

        Args:
            zone: HVAC zone identifier (e.g., 'zone-1', 'datacenter-A-row-3')

        Returns:
            ThermalData with temperature, humidity, and energy consumption
        """
        # Try to load zone configuration from etcd
        config = self._load_zone_config(zone)

        # Simulate realistic variations
        temperature = self._simulate_temperature(config)
        humidity = self._simulate_humidity(config)

        source = "etcd-hvac-config" if config.zone_id == zone else "fallback-default"

        logging.info(
            f"Thermal data for zone '{zone}': {temperature:.1f}°C, "
            f"{humidity:.1f}% humidity (source: {source})"
        )

        return ThermalData(
            temperature_c=temperature,
            humidity_percent=humidity,
            energy_consumption_kwh=config.energy_consumption_kwh,
            zone=zone,
            source=source,
        )

    def _load_zone_config(self, zone: str) -> HVACZoneConfig:
        """Load zone configuration from etcd.

        Args:
            zone: Zone identifier

        Returns:
            HVACZoneConfig from etcd or default fallback
        """
        try:
            key = f"{self.ETCD_HVAC_PREFIX}/{zone}"
            value, metadata = self.etcd_client.get(key)

            if value is None:
                logging.warning(
                    f"HVAC zone '{zone}' not found in etcd, using default config"
                )
                return self.DEFAULT_CONFIG

            # Parse JSON configuration
            config_dict = json.loads(value.decode("utf-8"))
            config = HVACZoneConfig.from_dict(config_dict)

            logging.debug(f"Loaded HVAC zone config for '{zone}' from etcd")
            return config

        except Exception as e:
            logging.error(f"Failed to load HVAC zone config for '{zone}': {e}")
            return self.DEFAULT_CONFIG

    def _simulate_temperature(self, config: HVACZoneConfig) -> float:
        """Simulate realistic temperature with variations.

        Args:
            config: Zone configuration

        Returns:
            Simulated temperature in Celsius
        """
        # Add random variation within configured variance
        variation = random.uniform(
            -config.temperature_variance, config.temperature_variance
        )
        temperature = config.base_temperature_c + variation

        # Clamp to reasonable datacenter range (15-30°C)
        return max(15.0, min(30.0, temperature))

    def _simulate_humidity(self, config: HVACZoneConfig) -> float:
        """Simulate realistic humidity with variations.

        Args:
            config: Zone configuration

        Returns:
            Simulated humidity percentage
        """
        # Add random variation within configured variance
        variation = random.uniform(-config.humidity_variance, config.humidity_variance)
        humidity = config.base_humidity_percent + variation

        # Clamp to reasonable datacenter range (30-60%)
        return max(30.0, min(60.0, humidity))

    def save_zone_config(self, config: HVACZoneConfig) -> bool:
        """Save HVAC zone configuration to etcd.

        Args:
            config: Zone configuration to save

        Returns:
            True if successful, False otherwise
        """
        try:
            key = f"{self.ETCD_HVAC_PREFIX}/{config.zone_id}"
            value = json.dumps(config.to_dict())

            self.etcd_client.put(key, value)

            logging.info(f"Saved HVAC zone config for '{config.zone_id}' to etcd")
            return True

        except Exception as e:
            logging.error(f"Failed to save HVAC zone config for '{config.zone_id}': {e}")
            return False

    def list_zones(self) -> list[str]:
        """List all HVAC zones configured in etcd.

        Returns:
            List of zone identifiers
        """
        try:
            zones = []
            prefix = f"{self.ETCD_HVAC_PREFIX}/"

            for value, metadata in self.etcd_client.get_prefix(prefix):
                # Extract zone ID from key
                zone_id = metadata.key.decode("utf-8").replace(prefix, "")
                zones.append(zone_id)

            logging.info(f"Found {len(zones)} HVAC zones in etcd")
            return zones

        except Exception as e:
            logging.error(f"Failed to list HVAC zones: {e}")
            return []

    def delete_zone_config(self, zone: str) -> bool:
        """Delete HVAC zone configuration from etcd.

        Args:
            zone: Zone identifier

        Returns:
            True if successful, False otherwise
        """
        try:
            key = f"{self.ETCD_HVAC_PREFIX}/{zone}"
            self.etcd_client.delete(key)

            logging.info(f"Deleted HVAC zone config for '{zone}' from etcd")
            return True

        except Exception as e:
            logging.error(f"Failed to delete HVAC zone config for '{zone}': {e}")
            return False
