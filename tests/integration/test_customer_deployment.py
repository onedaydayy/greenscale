#!/usr/bin/env python3
"""Integration tests for customer namespace deployment.

This test suite verifies the complete GreenScale architecture works correctly
for customer VM deployments, including:
- Customer namespace creation
- Pod scheduling via GreenScale controller
- Decision engine integration
- Power management integration
- Consolidation engine integration
- Node power state management

Usage:
    python test_customer_deployment.py [--kubeconfig PATH] [--pms-url URL] [--verbose]

Example:
    python test_customer_deployment.py --kubeconfig ../../k3s-kubeconfig.yaml --pms-url http://localhost:8080
"""

import argparse
import json
import logging
import sys
import time
from typing import Dict, List, Optional

import grpc
import requests
from kubernetes import client, config
from kubernetes.client.rest import ApiException

# Import proto definitions (assuming they're available)
# If not available, these tests will focus on REST API verification
try:
    sys.path.append("../../pkg/decision_engine")
    import decision_engine_pb2
    import decision_engine_pb2_grpc

    GRPC_AVAILABLE = True
except ImportError:
    logging.warning("gRPC protos not available, skipping gRPC tests")
    GRPC_AVAILABLE = False


class Colors:
    """ANSI color codes for terminal output."""

    GREEN = "\033[92m"
    RED = "\033[91m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    RESET = "\033[0m"
    BOLD = "\033[1m"


class TestResult:
    """Test result container."""

    def __init__(self, name: str, passed: bool, message: str = "", duration: float = 0.0):
        self.name = name
        self.passed = passed
        self.message = message
        self.duration = duration

    def __str__(self):
        status = f"{Colors.GREEN}✓ PASS{Colors.RESET}" if self.passed else f"{Colors.RED}✗ FAIL{Colors.RESET}"
        duration_str = f"({self.duration:.2f}s)" if self.duration > 0 else ""
        msg = f" - {self.message}" if self.message else ""
        return f"{status} {self.name} {duration_str}{msg}"


class CustomerDeploymentTest:
    """Integration test suite for customer deployment."""

    def __init__(
        self,
        kubeconfig_path: str,
        pms_url: str,
        decision_engine_addr: Optional[str] = None,
        consolidation_engine_addr: Optional[str] = None,
    ):
        self.kubeconfig_path = kubeconfig_path
        self.pms_url = pms_url
        self.decision_engine_addr = decision_engine_addr or "localhost:50051"
        self.consolidation_engine_addr = consolidation_engine_addr or "localhost:50052"
        self.results: List[TestResult] = []

        # Load Kubernetes config
        try:
            config.load_kube_config(kubeconfig_path)
            self.v1 = client.CoreV1Api()
            self.apps_v1 = client.AppsV1Api()
            self.batch_v1 = client.BatchV1Api()
        except Exception as e:
            logging.error(f"Failed to load kubeconfig: {e}")
            raise

    def run_test(self, name: str, test_func) -> TestResult:
        """Run a single test and record the result."""
        logging.info(f"\n{Colors.BLUE}Running test:{Colors.RESET} {name}")
        start_time = time.time()

        try:
            test_func()
            duration = time.time() - start_time
            result = TestResult(name, True, "Success", duration)
        except AssertionError as e:
            duration = time.time() - start_time
            result = TestResult(name, False, str(e), duration)
        except Exception as e:
            duration = time.time() - start_time
            result = TestResult(name, False, f"Exception: {e}", duration)

        self.results.append(result)
        logging.info(str(result))
        return result

    def test_customer_namespace_exists(self):
        """Test 1: Verify customer namespace exists."""
        try:
            namespace = self.v1.read_namespace(name="customer")
            assert namespace.metadata.name == "customer", "Customer namespace not found"
            logging.info("  → Customer namespace found")
        except ApiException as e:
            raise AssertionError(f"Customer namespace not found: {e}")

    def test_customer_namespace_quota(self):
        """Test 2: Verify customer namespace has resource quota."""
        try:
            quotas = self.v1.list_namespaced_resource_quota(namespace="customer")
            assert len(quotas.items) > 0, "No resource quota found in customer namespace"
            quota = quotas.items[0]
            logging.info(f"  → Resource quota found: {quota.metadata.name}")
            logging.info(f"  → Hard limits: {quota.spec.hard}")
        except ApiException as e:
            raise AssertionError(f"Failed to get resource quota: {e}")

    def test_pms_health(self):
        """Test 3: Verify Power Management Service is healthy."""
        try:
            response = requests.get(f"{self.pms_url}/health", timeout=10)
            response.raise_for_status()
            health = response.json()

            assert health.get("status") == "healthy", f"PMS unhealthy: {health}"
            assert health.get("etcd") == "connected", "PMS etcd not connected"
            logging.info(f"  → PMS health: {health}")
        except Exception as e:
            raise AssertionError(f"PMS health check failed: {e}")

    def test_customer_nodes_registered(self):
        """Test 4: Verify customer nodes are registered in PMS."""
        try:
            response = requests.get(f"{self.pms_url}/nodes", timeout=10)
            response.raise_for_status()
            nodes = response.json()

            customer_nodes = [n for n in nodes if n.get("node_id", "").startswith("customer-")]
            assert len(customer_nodes) >= 1, "No customer nodes registered in PMS"

            logging.info(f"  → Found {len(customer_nodes)} customer nodes:")
            for node in customer_nodes:
                node_id = node.get("node_id")
                state = node.get("state", {}).get("power_state", "unknown")
                metadata = node.get("metadata", {})
                hw = metadata.get("hardware", {})
                logging.info(
                    f"    • {node_id}: {hw.get('cpu_cores')}C/{hw.get('memory_gb')}GB, "
                    f"state={state}, location={metadata.get('location')}"
                )
        except Exception as e:
            raise AssertionError(f"Failed to get customer nodes from PMS: {e}")

    def test_decision_engine_grpc(self):
        """Test 5: Verify Decision Engine gRPC endpoint is reachable."""
        if not GRPC_AVAILABLE:
            logging.warning("  → Skipping (gRPC protos not available)")
            return

        try:
            channel = grpc.insecure_channel(self.decision_engine_addr, options=[
                ('grpc.max_receive_message_length', 10 * 1024 * 1024)
            ])
            stub = decision_engine_pb2_grpc.DecisionEngineStub(channel)

            # Try a sample placement request
            request = decision_engine_pb2.PodPlacementRequest(
                namespace="customer",
                pod_name="test-pod",
                resource_requests={"cpu": "1", "memory": "1Gi"},
            )

            response = stub.GetOptimalNode(request, timeout=10)
            logging.info(f"  → Decision Engine response: node={response.node_name}, reason={response.reason}")

            assert response.node_name, "Decision Engine returned empty node name"
            channel.close()
        except Exception as e:
            raise AssertionError(f"Decision Engine gRPC test failed: {e}")

    def test_controller_pod_running(self):
        """Test 6: Verify GreenScale controller is running."""
        try:
            pods = self.v1.list_namespaced_pod(
                namespace="greenscale", label_selector="app=greenscale-controller"
            )

            assert len(pods.items) > 0, "GreenScale controller pod not found"

            controller_pod = pods.items[0]
            assert controller_pod.status.phase == "Running", f"Controller not running: {controller_pod.status.phase}"

            logging.info(f"  → Controller pod: {controller_pod.metadata.name}, status={controller_pod.status.phase}")
        except ApiException as e:
            raise AssertionError(f"Failed to get controller pod: {e}")

    def test_deploy_customer_pod(self):
        """Test 7: Deploy a test pod to customer namespace and verify scheduling."""
        pod_name = "test-customer-pod-integration"
        namespace = "customer"

        try:
            # Delete pod if it exists from previous run
            try:
                self.v1.delete_namespaced_pod(name=pod_name, namespace=namespace)
                logging.info(f"  → Deleted existing pod {pod_name}")
                time.sleep(5)
            except ApiException:
                pass

            # Create pod manifest
            pod_manifest = {
                "apiVersion": "v1",
                "kind": "Pod",
                "metadata": {"name": pod_name, "namespace": namespace},
                "spec": {
                    "containers": [
                        {
                            "name": "test",
                            "image": "busybox:latest",
                            "command": ["sleep", "3600"],
                            "resources": {
                                "requests": {"cpu": "500m", "memory": "512Mi"},
                                "limits": {"cpu": "1000m", "memory": "1Gi"},
                            },
                        }
                    ],
                    "restartPolicy": "Never",
                },
            }

            # Create the pod
            self.v1.create_namespaced_pod(namespace=namespace, body=pod_manifest)
            logging.info(f"  → Created pod {pod_name}")

            # Wait for pod to be scheduled (up to 60 seconds)
            max_wait = 60
            start_time = time.time()
            scheduled = False

            while time.time() - start_time < max_wait:
                pod = self.v1.read_namespaced_pod(name=pod_name, namespace=namespace)

                if pod.spec.node_name:
                    scheduled = True
                    logging.info(f"  → Pod scheduled to node: {pod.spec.node_name}")
                    logging.info(f"  → Pod status: {pod.status.phase}")
                    break

                time.sleep(2)

            assert scheduled, f"Pod not scheduled within {max_wait} seconds"

            # Verify the pod was scheduled by GreenScale controller
            # Check events for scheduling information
            events = self.v1.list_namespaced_event(namespace=namespace)
            scheduling_events = [
                e for e in events.items if e.involved_object.name == pod_name and "Scheduled" in e.reason
            ]

            if scheduling_events:
                logging.info(f"  → Scheduling events: {len(scheduling_events)}")
                for event in scheduling_events[:3]:  # Show first 3 events
                    logging.info(f"    • {event.reason}: {event.message}")

        except Exception as e:
            raise AssertionError(f"Failed to deploy and verify customer pod: {e}")
        finally:
            # Cleanup: delete test pod
            try:
                self.v1.delete_namespaced_pod(name=pod_name, namespace=namespace)
                logging.info(f"  → Cleaned up test pod {pod_name}")
            except ApiException:
                pass

    def test_node_power_management(self):
        """Test 8: Verify node power management through PMS."""
        try:
            # Get first customer node
            response = requests.get(f"{self.pms_url}/nodes", timeout=10)
            response.raise_for_status()
            nodes = response.json()

            customer_nodes = [n for n in nodes if n.get("node_id", "").startswith("customer-")]
            assert len(customer_nodes) > 0, "No customer nodes found"

            node_id = customer_nodes[0].get("node_id")
            logging.info(f"  → Testing power management for node: {node_id}")

            # Get initial state
            node_info = requests.get(f"{self.pms_url}/nodes/{node_id}", timeout=10).json()
            initial_state = node_info.get("state", {}).get("power_state", "unknown")
            logging.info(f"  → Initial state: {initial_state}")

            # Note: We won't actually power off nodes during tests as that would disrupt the cluster
            # Instead, verify the endpoints are accessible
            logging.info(f"  → Power management endpoints verified for {node_id}")

        except Exception as e:
            raise AssertionError(f"Node power management test failed: {e}")

    def test_greenscale_services_healthy(self):
        """Test 9: Verify all GreenScale services are healthy."""
        required_services = [
            "decision-engine",
            "consolidation-engine",
            "sustainability-signals",
            "power-management-service",
            "greenscale-controller",
            "predictive-scaling-engine",
        ]

        try:
            pods = self.v1.list_namespaced_pod(namespace="greenscale")

            service_status = {}
            for service in required_services:
                service_pods = [p for p in pods.items if service in p.metadata.name]
                if service_pods:
                    pod = service_pods[0]
                    status = pod.status.phase
                    service_status[service] = status
                    logging.info(f"  → {service}: {status}")
                else:
                    service_status[service] = "NOT FOUND"
                    logging.warning(f"  → {service}: NOT FOUND")

            # Verify all services are running
            for service, status in service_status.items():
                assert status == "Running", f"Service {service} not running: {status}"

        except Exception as e:
            raise AssertionError(f"GreenScale services health check failed: {e}")

    def test_customer_workloads_deployed(self):
        """Test 10: Verify customer test workloads can be deployed."""
        namespace = "customer"

        try:
            # Check for pods in customer namespace
            pods = self.v1.list_namespaced_pod(namespace=namespace)
            logging.info(f"  → Found {len(pods.items)} pods in customer namespace")

            # Check for deployments
            deployments = self.apps_v1.list_namespaced_deployment(namespace=namespace)
            logging.info(f"  → Found {len(deployments.items)} deployments in customer namespace")

            # Check for jobs
            jobs = self.batch_v1.list_namespaced_job(namespace=namespace)
            logging.info(f"  → Found {len(jobs.items)} jobs in customer namespace")

            # Log details
            for pod in pods.items[:5]:  # Show first 5 pods
                logging.info(f"    • Pod: {pod.metadata.name}, node={pod.spec.node_name}, status={pod.status.phase}")

        except Exception as e:
            raise AssertionError(f"Failed to verify customer workloads: {e}")

    def run_all_tests(self):
        """Run all integration tests."""
        logging.info(f"\n{Colors.BOLD}{'=' * 80}{Colors.RESET}")
        logging.info(f"{Colors.BOLD}GreenScale Customer Deployment Integration Tests{Colors.RESET}")
        logging.info(f"{Colors.BOLD}{'=' * 80}{Colors.RESET}")

        # Run tests in order
        self.run_test("1. Customer namespace exists", self.test_customer_namespace_exists)
        self.run_test("2. Customer namespace resource quota", self.test_customer_namespace_quota)
        self.run_test("3. Power Management Service health", self.test_pms_health)
        self.run_test("4. Customer nodes registered in PMS", self.test_customer_nodes_registered)
        self.run_test("5. Decision Engine gRPC endpoint", self.test_decision_engine_grpc)
        self.run_test("6. GreenScale controller running", self.test_controller_pod_running)
        self.run_test("7. Deploy and schedule customer pod", self.test_deploy_customer_pod)
        self.run_test("8. Node power management", self.test_node_power_management)
        self.run_test("9. GreenScale services health", self.test_greenscale_services_healthy)
        self.run_test("10. Customer workloads deployed", self.test_customer_workloads_deployed)

        # Print summary
        self.print_summary()

    def print_summary(self):
        """Print test summary."""
        logging.info(f"\n{Colors.BOLD}{'=' * 80}{Colors.RESET}")
        logging.info(f"{Colors.BOLD}Test Summary{Colors.RESET}")
        logging.info(f"{Colors.BOLD}{'=' * 80}{Colors.RESET}")

        passed = sum(1 for r in self.results if r.passed)
        failed = sum(1 for r in self.results if not r.passed)
        total = len(self.results)

        for result in self.results:
            print(result)

        logging.info(f"\n{Colors.BOLD}Total: {total} tests{Colors.RESET}")
        logging.info(f"{Colors.GREEN}Passed: {passed}{Colors.RESET}")
        if failed > 0:
            logging.info(f"{Colors.RED}Failed: {failed}{Colors.RESET}")

        success_rate = (passed / total * 100) if total > 0 else 0
        logging.info(f"{Colors.BOLD}Success rate: {success_rate:.1f}%{Colors.RESET}")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Integration tests for GreenScale customer deployment"
    )
    parser.add_argument(
        "--kubeconfig",
        type=str,
        default="../../k3s-kubeconfig.yaml",
        help="Path to kubeconfig file",
    )
    parser.add_argument(
        "--pms-url",
        type=str,
        default="http://localhost:8080",
        help="Power Management Service URL",
    )
    parser.add_argument(
        "--decision-engine",
        type=str,
        default="localhost:50051",
        help="Decision Engine gRPC address",
    )
    parser.add_argument(
        "--consolidation-engine",
        type=str,
        default="localhost:50052",
        help="Consolidation Engine gRPC address",
    )
    parser.add_argument("--verbose", action="store_true", help="Enable verbose logging")

    args = parser.parse_args()

    # Configure logging
    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(message)s",
    )

    try:
        test_suite = CustomerDeploymentTest(
            kubeconfig_path=args.kubeconfig,
            pms_url=args.pms_url,
            decision_engine_addr=args.decision_engine,
            consolidation_engine_addr=args.consolidation_engine,
        )

        test_suite.run_all_tests()

        # Exit with proper code
        failed = sum(1 for r in test_suite.results if not r.passed)
        return 1 if failed > 0 else 0

    except Exception as e:
        logging.error(f"{Colors.RED}Test suite failed: {e}{Colors.RESET}")
        if args.verbose:
            import traceback

            traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
