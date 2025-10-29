#!/usr/bin/env python3
"""Initialize HVAC zones in etcd for the GreenScale sustainability signals service.

This script populates etcd with sample HVAC zone configurations that can be used
for thermal data queries. Each zone has a base temperature, humidity, and energy
consumption with realistic variance.

Usage:
    python init_hvac_zones.py [--etcd-endpoints ENDPOINTS]

Example:
    python init_hvac_zones.py --etcd-endpoints localhost:2379
    python init_hvac_zones.py --etcd-endpoints etcd.datastore.svc.cluster.local:2379
"""
import argparse
import logging
import sys

import etcd3

from thermal_provider import HVACZoneConfig, EtcdThermalProvider


# Sample HVAC zone configurations
# These match the zones from setup_hvac_zones.py for consistency
SAMPLE_ZONES = [
    HVACZoneConfig(
        zone_id="datacenter-A-row-1",
        base_temperature_c=20.0,
        base_humidity_percent=45.0,
        energy_consumption_kwh=3.5,
        temperature_variance=1.5,
        humidity_variance=3.0,
    ),
    HVACZoneConfig(
        zone_id="datacenter-A-row-2",
        base_temperature_c=22.0,
        base_humidity_percent=47.0,
        energy_consumption_kwh=4.2,
        temperature_variance=2.0,
        humidity_variance=4.0,
    ),
    HVACZoneConfig(
        zone_id="datacenter-B-row-1",
        base_temperature_c=21.0,
        base_humidity_percent=44.0,
        energy_consumption_kwh=3.8,
        temperature_variance=1.8,
        humidity_variance=3.5,
    ),
    HVACZoneConfig(
        zone_id="datacenter-B-row-2",
        base_temperature_c=24.0,
        base_humidity_percent=50.0,
        energy_consumption_kwh=5.5,
        temperature_variance=2.5,
        humidity_variance=5.0,
    ),
    HVACZoneConfig(
        zone_id="datacenter-C-row-1",
        base_temperature_c=26.0,
        base_humidity_percent=52.0,
        energy_consumption_kwh=6.8,
        temperature_variance=3.0,
        humidity_variance=6.0,
    ),
    HVACZoneConfig(
        zone_id="datacenter-C-row-2",
        base_temperature_c=23.0,
        base_humidity_percent=48.0,
        energy_consumption_kwh=4.8,
        temperature_variance=2.2,
        humidity_variance=4.5,
    ),
    HVACZoneConfig(
        zone_id="default",
        base_temperature_c=22.0,
        base_humidity_percent=45.0,
        energy_consumption_kwh=5.0,
        temperature_variance=2.0,
        humidity_variance=5.0,
    ),
]


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Initialize HVAC zones in etcd for GreenScale"
    )
    parser.add_argument(
        "--etcd-endpoints",
        type=str,
        default="localhost:2379",
        help="etcd endpoints (default: localhost:2379)",
    )
    parser.add_argument(
        "--clear-existing",
        action="store_true",
        help="Clear all existing HVAC zones before initializing",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose logging",
    )
    return parser.parse_args()


def connect_to_etcd(endpoints: str):
    """Connect to etcd.

    Args:
        endpoints: etcd connection string (host:port)

    Returns:
        Connected etcd3 client

    Raises:
        Exception: If connection fails
    """
    # Parse host and port
    if ":" in endpoints:
        host, port_str = endpoints.split(":", 1)
        port = int(port_str)
    else:
        host = endpoints
        port = 2379

    logging.info(f"Connecting to etcd at {host}:{port}")

    try:
        client = etcd3.client(host=host, port=port)
        # Test connection
        client.get("/_health_check")
        logging.info(f"Successfully connected to etcd at {host}:{port}")
        return client
    except Exception as e:
        logging.error(f"Failed to connect to etcd: {e}")
        raise


def clear_hvac_zones(provider: EtcdThermalProvider):
    """Clear all existing HVAC zones from etcd.

    Args:
        provider: EtcdThermalProvider instance
    """
    zones = provider.list_zones()
    if not zones:
        logging.info("No existing HVAC zones to clear")
        return

    logging.info(f"Clearing {len(zones)} existing HVAC zones...")
    for zone in zones:
        if provider.delete_zone_config(zone):
            logging.info(f"  ✓ Deleted zone: {zone}")
        else:
            logging.warning(f"  ✗ Failed to delete zone: {zone}")


def initialize_zones(provider: EtcdThermalProvider, zones: list[HVACZoneConfig]):
    """Initialize HVAC zones in etcd.

    Args:
        provider: EtcdThermalProvider instance
        zones: List of HVACZoneConfig to initialize
    """
    logging.info(f"Initializing {len(zones)} HVAC zones...")

    success_count = 0
    for zone_config in zones:
        if provider.save_zone_config(zone_config):
            logging.info(
                f"  ✓ Created zone: {zone_config.zone_id} "
                f"({zone_config.base_temperature_c}°C, "
                f"{zone_config.base_humidity_percent}% RH, "
                f"{zone_config.energy_consumption_kwh} kWh)"
            )
            success_count += 1
        else:
            logging.error(f"  ✗ Failed to create zone: {zone_config.zone_id}")

    logging.info(f"Successfully initialized {success_count}/{len(zones)} zones")


def verify_zones(provider: EtcdThermalProvider):
    """Verify that zones were created successfully.

    Args:
        provider: EtcdThermalProvider instance
    """
    logging.info("Verifying HVAC zones...")
    zones = provider.list_zones()

    if not zones:
        logging.warning("No HVAC zones found in etcd!")
        return

    logging.info(f"Found {len(zones)} HVAC zones in etcd:")
    for zone_id in sorted(zones):
        # Get thermal data to verify it works
        data = provider.get_thermal_data(zone_id)
        logging.info(
            f"  ✓ {zone_id}: {data.temperature_c:.1f}°C, "
            f"{data.humidity_percent:.1f}% RH, "
            f"{data.energy_consumption_kwh:.1f} kWh "
            f"(source: {data.source})"
        )


def main():
    """Main entry point."""
    args = parse_args()

    # Configure logging
    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="[%(levelname)s] %(message)s",
    )

    try:
        # Connect to etcd
        etcd_client = connect_to_etcd(args.etcd_endpoints)

        # Create thermal provider
        provider = EtcdThermalProvider(etcd_client)

        # Clear existing zones if requested
        if args.clear_existing:
            clear_hvac_zones(provider)

        # Initialize sample zones
        initialize_zones(provider, SAMPLE_ZONES)

        # Verify zones were created
        verify_zones(provider)

        logging.info("✓ HVAC zone initialization complete!")
        return 0

    except Exception as e:
        logging.error(f"✗ HVAC zone initialization failed: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
