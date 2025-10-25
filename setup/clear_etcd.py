#!/usr/bin/env python3
"""
Clear all GreenScale data from etcd database.

This script removes all data under the /greenscale prefix, effectively
resetting the database for fresh initialization.

Usage:
    # Clear all GreenScale data
    python3 clear_etcd.py --etcd-endpoints localhost:2379

    # Dry run (show what would be deleted)
    python3 clear_etcd.py --etcd-endpoints localhost:2379 --dry-run

    # Verbose output
    python3 clear_etcd.py --etcd-endpoints localhost:2379 --verbose
"""

import argparse
import sys
import logging

try:
    import etcd3
except ImportError:
    print("Error: etcd3 module not installed.")
    print("Install with: pip install git+https://github.com/kragniz/python-etcd3.git@e58a899579ba416449c4e225b61f039457c8072a")
    sys.exit(1)


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Clear all GreenScale data from etcd database",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--etcd-endpoints",
        default="localhost:2379",
        help="etcd endpoints (default: localhost:2379)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be deleted without actually deleting"
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose logging"
    )
    return parser.parse_args()


def main():
    args = parse_args()

    # Configure logging
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )

    # Parse etcd endpoint
    host, port = args.etcd_endpoints.split(":")
    port = int(port)

    try:
        # Connect to etcd
        logging.info(f"Connecting to etcd at {host}:{port}...")
        client = etcd3.client(host=host, port=port)

        # List all keys under /greenscale prefix
        logging.info("Scanning for GreenScale data under /greenscale prefix...")
        keys_to_delete = []

        for value, metadata in client.get_prefix("/greenscale"):
            key = metadata.key.decode('utf-8')
            keys_to_delete.append(key)
            logging.debug(f"Found key: {key}")

        if not keys_to_delete:
            print("✓ No GreenScale data found in etcd (database is clean)")
            return 0

        print(f"\nFound {len(keys_to_delete)} keys to delete:")

        # Group keys by prefix for better readability
        hvac_zones = [k for k in keys_to_delete if "/hvac_zones/" in k]
        nodes = [k for k in keys_to_delete if "/nodes/" in k]
        other = [k for k in keys_to_delete if k not in hvac_zones and k not in nodes]

        if hvac_zones:
            print(f"\n  HVAC Zones ({len(hvac_zones)} keys):")
            for key in sorted(hvac_zones)[:5]:  # Show first 5
                print(f"    - {key}")
            if len(hvac_zones) > 5:
                print(f"    ... and {len(hvac_zones) - 5} more")

        if nodes:
            print(f"\n  Nodes ({len(nodes)} keys):")
            for key in sorted(nodes)[:5]:  # Show first 5
                print(f"    - {key}")
            if len(nodes) > 5:
                print(f"    ... and {len(nodes) - 5} more")

        if other:
            print(f"\n  Other ({len(other)} keys):")
            for key in sorted(other):
                print(f"    - {key}")

        if args.dry_run:
            print("\n⚠ DRY RUN: No data was deleted")
            return 0

        # Confirm deletion
        print(f"\n⚠ WARNING: This will delete all {len(keys_to_delete)} keys!")
        response = input("Are you sure you want to continue? (yes/no): ")

        if response.lower() != "yes":
            print("✗ Deletion cancelled")
            return 1

        # Delete all keys
        logging.info("Deleting all GreenScale data...")
        deleted_count = client.delete_prefix("/greenscale")

        print(f"✓ Successfully deleted {deleted_count} keys from etcd")
        logging.info("Database cleanup complete")

        return 0

    except Exception as e:
        logging.error(f"Failed to clear etcd database: {e}")
        if args.verbose:
            import traceback
            traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
