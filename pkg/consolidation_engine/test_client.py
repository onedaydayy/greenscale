#!/usr/bin/env python3
"""
Test client for Consolidation Engine gRPC service.

This script provides a command-line interface to test the ConsolidationEngine
service without requiring grpcurl. It compiles proto files on-the-fly and
provides formatted output for testing consolidation triggers.

Usage:
    # Trigger consolidation (dry-run mode)
    python3 test_client.py --dry-run

    # Trigger actual consolidation
    python3 test_client.py

    # Use custom service address
    python3 test_client.py --host localhost --port 50052 --dry-run
"""

import argparse
import json
import os
import sys
from pathlib import Path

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
    proto_file = current_dir / "consolidation_engine.proto"
    pb2_file = current_dir / "consolidation_engine_pb2.py"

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
        Tuple of (ConsolidationEngineStub, pb2_module)
    """
    # Import generated modules
    try:
        import consolidation_engine_pb2
        import consolidation_engine_pb2_grpc
    except ImportError:
        print_error("Failed to import generated proto modules")
        print_info("Try running: python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. consolidation_engine.proto")
        sys.exit(1)

    # Create channel
    address = f"{host}:{port}"
    print_info(f"Connecting to {address}...")

    channel = grpc.insecure_channel(address)
    stub = consolidation_engine_pb2_grpc.ConsolidationEngineStub(channel)

    return stub, consolidation_engine_pb2


def trigger_consolidation(stub, pb2_module, dry_run: bool = False, json_output: bool = False):
    """Trigger consolidation via TriggerConsolidation RPC.

    Args:
        stub: gRPC client stub
        pb2_module: Generated pb2 module
        dry_run: Whether to run in dry-run mode
        json_output: Whether to output JSON format

    Returns:
        Consolidation status dict
    """
    try:
        # Build request
        request = pb2_module.ConsolidationRequest(dry_run=dry_run)

        # Make RPC call
        response = stub.TriggerConsolidation(request, timeout=30.0)

        result = {
            "success": response.success,
            "message": response.message,
            "affected_nodes": list(response.affected_nodes),
            "dry_run": dry_run,
            "status": "success"
        }

        if json_output:
            print(json.dumps(result, indent=2))
        else:
            mode = "Dry-Run" if dry_run else "Live"
            print(f"\n{Colors.BOLD}Consolidation Triggered ({mode} Mode):{Colors.NC}")

            if response.success:
                print_success(f"{response.message}")
            else:
                print_warning(f"{response.message}")

            if response.affected_nodes:
                print(f"\n{Colors.BOLD}Affected Nodes:{Colors.NC}")
                for node in response.affected_nodes:
                    print(f"  - {Colors.CYAN}{node}{Colors.NC}")
            else:
                print_info("No nodes affected by consolidation")

        return result

    except grpc.RpcError as e:
        result = {
            "status": "error",
            "error_code": e.code().name,
            "error_details": e.details(),
            "dry_run": dry_run
        }

        if json_output:
            print(json.dumps(result, indent=2))
        else:
            print_error(f"Consolidation failed: {e.code().name}")
            print_error(f"Details: {e.details()}")

        return result


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Test client for Consolidation Engine gRPC service",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Trigger consolidation in dry-run mode (no actual changes)
  %(prog)s --dry-run

  # Trigger actual consolidation
  %(prog)s

  # Use custom service address with JSON output
  %(prog)s --host localhost --port 50052 --dry-run --json
"""
    )

    parser.add_argument(
        "--host",
        default=os.getenv("CONSOLIDATION_ENGINE_HOST", "localhost"),
        help="Service hostname (default: localhost, env: CONSOLIDATION_ENGINE_HOST)"
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("CONSOLIDATION_ENGINE_PORT", "50052")),
        help="Service port (default: 50052, env: CONSOLIDATION_ENGINE_PORT)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run consolidation in dry-run mode (no actual changes)"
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

    # Compile proto if needed
    if not args.no_compile:
        compile_proto_if_needed()

    # Create client stub
    try:
        stub, pb2_module = get_client_stub(args.host, args.port)
        print_success(f"Connected to consolidation-engine service")
    except Exception as e:
        print_error(f"Failed to connect: {e}")
        return 1

    # Trigger consolidation
    try:
        trigger_consolidation(stub, pb2_module, args.dry_run, args.json)

        print_success("\nConsolidation request completed")
        return 0

    except KeyboardInterrupt:
        print_warning("\n\nInterrupted by user")
        return 130
    except Exception as e:
        print_error(f"Request failed: {e}")
        if os.getenv("DEBUG"):
            import traceback
            traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
