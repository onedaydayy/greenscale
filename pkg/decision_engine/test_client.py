#!/usr/bin/env python3
"""
Test client for Decision Engine gRPC service.

This script provides a command-line interface to test the DecisionEngine
service without requiring grpcurl. It compiles proto files on-the-fly and
provides formatted output for testing pod placement decisions.

Usage:
    # Test small workload placement
    python3 test_client.py --scenario small

    # Test custom resource requirements
    python3 test_client.py --cpu 2 --memory 4Gi --pod my-app

    # Test multiple placement requests
    python3 test_client.py --scenario all

    # Use custom service address
    python3 test_client.py --host localhost --port 50053 --cpu 1 --memory 2Gi
"""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Optional, Dict

try:
    import grpc
    from grpc_tools import protoc
except ImportError:
    print("Error: grpcio and grpcio-tools not installed.")
    print("Install with: pip install grpcio grpcio-tools")
    sys.exit(1)

import decision_engine_pb2
import decision_engine_pb2_grpc



# Color codes for terminal output
class Colors:
    """ANSI color codes for terminal output."""
    GREEN = '\033[0;32m'
    RED = '\033[0;31m'
    YELLOW = '\033[1;33m'
    BLUE = '\033[0;34m'
    CYAN = '\033[0;36m'
    MAGENTA = '\033[0;35m'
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




def get_client_stub(host: str, port: int):
    """Create and return a gRPC client stub.

    Args:
        host: Service hostname
        port: Service port

    Returns:
        Tuple of (DecisionEngineStub, pb2_module)
    """


    # Create channel
    address = f"{host}:{port}"
    print_info(f"Connecting to {address}...")

    channel = grpc.insecure_channel(address)
    stub = decision_engine_pb2_grpc.DecisionEngineStub(channel)

    return stub, decision_engine_pb2


def parse_cpu_request(cpu_str: str) -> str:
    """Parse CPU request string and validate format.

    Args:
        cpu_str: CPU request (e.g., "2", "500m", "2000m")

    Returns:
        Validated CPU request string

    Raises:
        ValueError: If format is invalid
    """
    if cpu_str.endswith('m'):
        # Millicores
        try:
            millis = int(cpu_str[:-1])
            if millis <= 0:
                raise ValueError("CPU must be positive")
            return cpu_str
        except ValueError:
            raise ValueError(f"Invalid CPU millicore format: {cpu_str}")
    else:
        # Whole cores
        try:
            cores = float(cpu_str)
            if cores <= 0:
                raise ValueError("CPU must be positive")
            return cpu_str
        except ValueError:
            raise ValueError(f"Invalid CPU format: {cpu_str}")


def parse_memory_request(mem_str: str) -> str:
    """Parse memory request string and validate format.

    Args:
        mem_str: Memory request (e.g., "4Gi", "2048Mi", "4G")

    Returns:
        Validated memory request string

    Raises:
        ValueError: If format is invalid
    """
    valid_suffixes = ['Gi', 'Mi', 'G', 'M', 'Ki', 'K']

    # Check if it has a valid suffix
    has_suffix = False
    for suffix in valid_suffixes:
        if mem_str.endswith(suffix):
            has_suffix = True
            try:
                value = float(mem_str[:-len(suffix)])
                if value <= 0:
                    raise ValueError("Memory must be positive")
                return mem_str
            except ValueError:
                raise ValueError(f"Invalid memory format: {mem_str}")

    if not has_suffix:
        # Try parsing as raw bytes
        try:
            value = int(mem_str)
            if value <= 0:
                raise ValueError("Memory must be positive")
            return mem_str
        except ValueError:
            raise ValueError(f"Invalid memory format: {mem_str}. Expected format: 4Gi, 2048Mi, etc.")


def test_placement(
    stub,
    pb2_module,
    namespace: str,
    pod_name: str,
    cpu: str,
    memory: str,
    labels: Optional[Dict[str, str]] = None,
    json_output: bool = False
):
    """Test GetOptimalNode RPC for pod placement.

    Args:
        stub: gRPC client stub
        pb2_module: Generated pb2 module
        namespace: Kubernetes namespace
        pod_name: Pod name
        cpu: CPU request
        memory: Memory request
        labels: Optional pod labels
        json_output: Whether to output JSON format

    Returns:
        Placement response dict
    """
    try:
        # Validate resource requests
        cpu = parse_cpu_request(cpu)
        memory = parse_memory_request(memory)

        # Build request
        resource_requests = {
            "cpu": cpu,
            "memory": memory
        }

        request = pb2_module.PodPlacementRequest(
            namespace=namespace,
            pod_name=pod_name,
            resource_requests=resource_requests,
            labels=labels or {}
        )

        # Make RPC call
        response = stub.GetOptimalNode(request, timeout=10.0)

        result = {
            "namespace": namespace,
            "pod_name": pod_name,
            "resource_requests": resource_requests,
            "selected_node": response.node_name,
            "reason": response.reason,
            "status": "success"
        }

        if json_output:
            print(json.dumps(result, indent=2))
        else:
            print(f"\n{Colors.BOLD}Placement Decision:{Colors.NC}")
            print(f"  Pod: {Colors.CYAN}{namespace}/{pod_name}{Colors.NC}")
            print(f"  Resources: {Colors.CYAN}{cpu} CPU, {memory} memory{Colors.NC}")
            print(f"  Selected Node: {Colors.GREEN}{Colors.BOLD}{response.node_name}{Colors.NC}")
            print(f"  Reason: {response.reason}")

        return result

    except grpc.RpcError as e:
        result = {
            "namespace": namespace,
            "pod_name": pod_name,
            "status": "error",
            "error_code": e.code().name,
            "error_details": e.details()
        }

        if json_output:
            print(json.dumps(result, indent=2))
        else:
            print_error(f"Placement failed: {e.code().name}")
            print_error(f"Details: {e.details()}")

        return result


def test_scenarios(stub, pb2_module):
    """Run predefined test scenarios.

    Args:
        stub: gRPC client stub
        pb2_module: Generated pb2 module
    """
    scenarios = [
        {
            "name": "Small Workload",
            "namespace": "default",
            "pod_name": "test-pod-small",
            "cpu": "500m",
            "memory": "1Gi"
        },
        {
            "name": "Medium Workload",
            "namespace": "default",
            "pod_name": "test-pod-medium",
            "cpu": "2",
            "memory": "4Gi"
        },
        {
            "name": "Large Workload",
            "namespace": "default",
            "pod_name": "test-pod-large",
            "cpu": "4",
            "memory": "8Gi"
        },
        {
            "name": "Memory-Intensive",
            "namespace": "default",
            "pod_name": "test-pod-memory",
            "cpu": "1",
            "memory": "16Gi"
        },
        {
            "name": "CPU-Intensive",
            "namespace": "default",
            "pod_name": "test-pod-cpu",
            "cpu": "8",
            "memory": "2Gi"
        }
    ]

    print(f"\n{Colors.BOLD}=== Running Test Scenarios ==={Colors.NC}")

    for scenario in scenarios:
        print(f"\n{Colors.BOLD}Scenario: {scenario['name']}{Colors.NC}")
        print(f"  Testing {scenario['cpu']} CPU, {scenario['memory']} memory...")

        test_placement(
            stub,
            pb2_module,
            scenario["namespace"],
            scenario["pod_name"],
            scenario["cpu"],
            scenario["memory"]
        )


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Test client for Decision Engine gRPC service",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Test small workload scenario
  %(prog)s --scenario small

  # Test custom pod placement
  %(prog)s --cpu 2 --memory 4Gi --pod my-app --namespace production

  # Test with millicore CPU
  %(prog)s --cpu 500m --memory 2Gi

  # Run all test scenarios
  %(prog)s --scenario all

  # Custom service address with JSON output
  %(prog)s --host localhost --port 50053 --cpu 1 --memory 2Gi --json
"""
    )

    parser.add_argument(
        "--host",
        default=os.getenv("DECISION_ENGINE_HOST", "localhost"),
        help="Service hostname (default: localhost, env: DECISION_ENGINE_HOST)"
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("DECISION_ENGINE_PORT", "50053")),
        help="Service port (default: 50053, env: DECISION_ENGINE_PORT)"
    )
    parser.add_argument(
        "--cpu",
        help="CPU request (e.g., 2, 500m, 2000m)"
    )
    parser.add_argument(
        "--memory",
        help="Memory request (e.g., 4Gi, 2048Mi, 4G)"
    )
    parser.add_argument(
        "--pod",
        default="test-pod",
        help="Pod name (default: test-pod)"
    )
    parser.add_argument(
        "--namespace",
        default="default",
        help="Kubernetes namespace (default: default)"
    )
    parser.add_argument(
        "--scenario",
        choices=["small", "medium", "large", "all"],
        help="Run predefined test scenario"
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output results in JSON format"
    )


    args = parser.parse_args()

    # Ensure we have something to do
    if not args.scenario and not (args.cpu and args.memory):
        parser.print_help()
        print(f"\n{Colors.YELLOW}Specify either --scenario or both --cpu and --memory{Colors.NC}")
        return 1

    # Create client stub
    try:
        stub, pb2_module = get_client_stub(args.host, args.port)
        print_success(f"Connected to decision-engine service")
    except Exception as e:
        print_error(f"Failed to connect: {e}")
        return 1

    # Run tests
    try:
        if args.scenario:
            if args.scenario == "all":
                test_scenarios(stub, pb2_module)
            else:
                # Map scenario names to resource specs
                scenarios = {
                    "small": ("500m", "1Gi"),
                    "medium": ("2", "4Gi"),
                    "large": ("4", "8Gi")
                }
                cpu, memory = scenarios[args.scenario]
                test_placement(
                    stub,
                    pb2_module,
                    args.namespace,
                    f"test-pod-{args.scenario}",
                    cpu,
                    memory,
                    json_output=args.json
                )
        else:
            # Custom resource request
            test_placement(
                stub,
                pb2_module,
                args.namespace,
                args.pod,
                args.cpu,
                args.memory,
                json_output=args.json
            )

        print_success("\nTest completed")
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
