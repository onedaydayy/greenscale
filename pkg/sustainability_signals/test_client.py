#!/usr/bin/env python3
"""
Test client for Sustainability Signals gRPC service.

This script provides a command-line interface to test the SustainabilitySignals
service without requiring grpcurl. It compiles proto files on-the-fly and
provides formatted output for testing.

Usage:
    # Test carbon intensity for multiple locations
    python3 test_client.py --carbon US GB SG FR

    # Test thermal data for HVAC zones
    python3 test_client.py --thermal datacenter-A-row-1 datacenter-B-row-2

    # Test all functionality
    python3 test_client.py --all

    # Use custom service address
    python3 test_client.py --host localhost --port 50053 --carbon US
"""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Optional

try:
    import grpc
    from grpc_tools import protoc
except ImportError:
    print("Error: grpcio and grpcio-tools not installed.")
    print("Install with: pip install grpcio grpcio-tools")
    sys.exit(1)


# Color codes for terminal output
class Colors:
    """ANSI color codes for terminal output."""
    GREEN = '\033[0;32m'
    RED = '\033[0;31m'
    YELLOW = '\033[1;33m'
    BLUE = '\033[0;34m'
    CYAN = '\033[0;36m'
    NC = '\033[0m'  # No Color
    BOLD = '\033[1m'


def print_success(msg: str):
    """Print success message in green."""
    print(f"{Colors.GREEN}✓{Colors.NC} {msg}")


def print_error(msg: str):
    """Print error message in red."""
    print(f"{Colors.RED}✗{Colors.NC} {msg}", file=sys.stderr)


def print_info(msg: str):
    """Print info message in blue."""
    print(f"{Colors.BLUE}ℹ{Colors.NC} {msg}")


def print_warning(msg: str):
    """Print warning message in yellow."""
    print(f"{Colors.YELLOW}⚠{Colors.NC} {msg}")


def compile_proto_if_needed():
    """Compile proto file if pb2 files don't exist."""
    current_dir = Path(__file__).parent
    proto_file = current_dir / "signals.proto"
    pb2_file = current_dir / "signals_pb2.py"

    if not proto_file.exists():
        print_error(f"Proto file not found: {proto_file}")
        sys.exit(1)

    # Check if proto needs compilation
    if not pb2_file.exists() or proto_file.stat().st_mtime > pb2_file.stat().st_mtime:
        print_info(f"Compiling {proto_file.name}...")

        result = protoc.main([
            'grpc_tools.protoc',
            f'-I{current_dir}',
            f'--python_out={current_dir}',
            f'--grpc_python_out={current_dir}',
            str(proto_file),
        ])

        if result != 0:
            print_error("Proto compilation failed")
            sys.exit(1)

        print_success("Proto compilation complete")


def get_client_stub(host: str, port: int):
    """Create and return a gRPC client stub.

    Args:
        host: Service hostname
        port: Service port

    Returns:
        SustainabilitySignalsStub instance
    """
    # Import generated modules
    try:
        import signals_pb2
        import signals_pb2_grpc
    except ImportError:
        print_error("Failed to import generated proto modules")
        print_info("Try running: python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. signals.proto")
        sys.exit(1)

    # Create channel
    address = f"{host}:{port}"
    print_info(f"Connecting to {address}...")

    channel = grpc.insecure_channel(address)
    stub = signals_pb2_grpc.SustainabilitySignalsStub(channel)

    return stub, signals_pb2


def test_carbon_intensity(stub, pb2_module, locations: list[str], json_output: bool = False):
    """Test GetCarbonIntensity RPC for multiple locations.

    Args:
        stub: gRPC client stub
        pb2_module: Generated pb2 module
        locations: List of location codes to query
        json_output: Whether to output JSON format
    """
    results = []

    for location in locations:
        try:
            request = pb2_module.LocationRequest(location=location)
            response = stub.GetCarbonIntensity(request, timeout=5.0)

            result = {
                "location": location,
                "grams_co2_per_kwh": response.grams_co2_per_kwh,
                "source": response.source,
                "status": "success"
            }
            results.append(result)

            if not json_output:
                print(f"\n{Colors.BOLD}Carbon Intensity for {location}:{Colors.NC}")
                print(f"  Intensity: {Colors.CYAN}{response.grams_co2_per_kwh:.2f}{Colors.NC} gCO₂/kWh")
                print(f"  Source: {response.source}")

        except grpc.RpcError as e:
            result = {
                "location": location,
                "status": "error",
                "error": str(e.details())
            }
            results.append(result)

            if not json_output:
                print_error(f"Failed to get carbon intensity for {location}: {e.details()}")

    if json_output:
        print(json.dumps(results, indent=2))

    return results


def test_thermal_data(stub, pb2_module, zones: list[str], json_output: bool = False):
    """Test GetThermalData RPC for multiple zones.

    Args:
        stub: gRPC client stub
        pb2_module: Generated pb2 module
        zones: List of HVAC zone IDs to query
        json_output: Whether to output JSON format
    """
    results = []

    for zone in zones:
        try:
            request = pb2_module.ZoneRequest(zone=zone)
            response = stub.GetThermalData(request, timeout=5.0)

            result = {
                "zone": zone,
                "temperature_c": response.temperature_c,
                "humidity_percent": response.humidity_percent,
                "source": response.source,
                "status": "success"
            }
            results.append(result)

            if not json_output:
                print(f"\n{Colors.BOLD}Thermal Data for {zone}:{Colors.NC}")
                print(f"  Temperature: {Colors.CYAN}{response.temperature_c:.1f}{Colors.NC}°C")
                print(f"  Humidity: {Colors.CYAN}{response.humidity_percent:.1f}{Colors.NC}%")
                print(f"  Source: {response.source}")

        except grpc.RpcError as e:
            result = {
                "zone": zone,
                "status": "error",
                "error": str(e.details())
            }
            results.append(result)

            if not json_output:
                print_error(f"Failed to get thermal data for {zone}: {e.details()}")

    if json_output:
        print(json.dumps(results, indent=2))

    return results


def test_all_scenarios(stub, pb2_module):
    """Run comprehensive tests of all service functionality."""
    print(f"\n{Colors.BOLD}=== Testing Carbon Intensity ==={Colors.NC}")
    test_carbon_intensity(stub, pb2_module, ["US", "GB", "SG", "FR", "DE"])

    print(f"\n{Colors.BOLD}=== Testing Thermal Data ==={Colors.NC}")
    test_thermal_data(stub, pb2_module, [
        "datacenter-A-row-1",
        "datacenter-A-row-2",
        "datacenter-B-row-1",
        "datacenter-B-row-2",
        "datacenter-C-row-1",
        "default"
    ])


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Test client for Sustainability Signals gRPC service",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Test carbon intensity for multiple locations
  %(prog)s --carbon US GB SG

  # Test thermal data for HVAC zones
  %(prog)s --thermal datacenter-A-row-1 datacenter-B-row-2

  # Test all functionality with default scenarios
  %(prog)s --all

  # Use custom service address with JSON output
  %(prog)s --host localhost --port 50053 --carbon US --json
"""
    )

    parser.add_argument(
        "--host",
        default=os.getenv("SUSTAINABILITY_SIGNALS_HOST", "localhost"),
        help="Service hostname (default: localhost, env: SUSTAINABILITY_SIGNALS_HOST)"
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("SUSTAINABILITY_SIGNALS_PORT", "50053")),
        help="Service port (default: 50053, env: SUSTAINABILITY_SIGNALS_PORT)"
    )
    parser.add_argument(
        "--carbon",
        nargs="+",
        metavar="LOCATION",
        help="Test carbon intensity for location codes (e.g., US GB SG)"
    )
    parser.add_argument(
        "--thermal",
        nargs="+",
        metavar="ZONE",
        help="Test thermal data for HVAC zones"
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Run all test scenarios"
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output results in JSON format"
    )
    parser.add_argument(
        "--no-compile",
        action="store_true",
        help="Skip proto compilation (assume pb2 files exist)"
    )

    args = parser.parse_args()

    # Ensure we have something to do
    if not (args.carbon or args.thermal or args.all):
        parser.print_help()
        print(f"\n{Colors.YELLOW}No test action specified. Use --carbon, --thermal, or --all{Colors.NC}")
        return 1

    # Compile proto if needed
    if not args.no_compile:
        compile_proto_if_needed()

    # Create client stub
    try:
        stub, pb2_module = get_client_stub(args.host, args.port)
        print_success(f"Connected to sustainability-signals service")
    except Exception as e:
        print_error(f"Failed to connect: {e}")
        return 1

    # Run tests
    try:
        if args.all:
            test_all_scenarios(stub, pb2_module)
        else:
            if args.carbon:
                test_carbon_intensity(stub, pb2_module, args.carbon, args.json)

            if args.thermal:
                test_thermal_data(stub, pb2_module, args.thermal, args.json)

        print_success("\nAll tests completed")
        return 0

    except KeyboardInterrupt:
        print_warning("\n\nTest interrupted by user")
        return 130
    except Exception as e:
        print_error(f"Test failed: {e}")
        if os.getenv("DEBUG"):
            import traceback
            traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
