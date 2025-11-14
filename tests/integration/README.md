# GreenScale Integration Tests

This directory contains integration tests for the GreenScale energy-aware Kubernetes scheduling system, with a focus on customer namespace deployment verification.

## Test Suite Overview

The integration test suite verifies the complete architecture works end-to-end:

```
Customer Pods → Controller → Decision Engine → Power Management → vmEngine → Node Assignment
                    ↓              ↓                   ↓
              Kubernetes API  Sustainability      etcd Storage
                             Signals + Prometheus
```

## Files

- **`test_customer_deployment.py`** - Main integration test suite with 10 comprehensive tests
- **`run_customer_tests.sh`** - Automated test runner that sets up environment and runs all tests
- **`README.md`** - This file

## Quick Start

### Prerequisites

- k3s cluster running with GreenScale services deployed
- `kubectl` configured with cluster access
- Python 3.8+ with pip
- Cluster kubeconfig file (default: `../../k3s-kubeconfig.yaml`)

### Install Python Dependencies

```bash
pip3 install kubernetes requests grpcio grpcio-tools
```

### Run All Tests (Automated)

The easiest way to run tests is using the automated runner:

```bash
./run_customer_tests.sh
```

This script will:
1. Check prerequisites
2. Set up port forwarding to Power Management Service
3. Deploy customer namespace
4. Register customer nodes
5. Deploy test workloads
6. Run all integration tests
7. Display results

### Run Tests Manually

For more control, run tests directly:

```bash
# Ensure PMS is accessible (port-forward if in cluster)
kubectl --kubeconfig ../../k3s-kubeconfig.yaml -n greenscale \
    port-forward svc/power-management-service 8080:8000 &

# Run tests
python3 test_customer_deployment.py \
    --kubeconfig ../../k3s-kubeconfig.yaml \
    --pms-url http://localhost:8080 \
    --decision-engine localhost:50051 \
    --consolidation-engine localhost:50052 \
    --verbose
```

## Test Cases

### 1. Customer Namespace Exists
Verifies the `customer` namespace is created and accessible.

**Expected**: Namespace `customer` exists

### 2. Customer Namespace Resource Quota
Verifies resource quotas are configured to prevent resource exhaustion.

**Expected**: ResourceQuota with CPU/memory limits exists

### 3. Power Management Service Health
Checks that PMS is running and connected to etcd.

**Expected**:
- PMS `/health` endpoint returns `{"status": "healthy", "etcd": "connected"}`

### 4. Customer Nodes Registered in PMS
Verifies customer nodes are registered in the Power Management Service.

**Expected**: At least one node with ID starting with `customer-` is registered

### 5. Decision Engine gRPC Endpoint
Tests the Decision Engine gRPC endpoint is reachable and responds correctly.

**Expected**:
- Can connect to Decision Engine on port 50051
- `GetOptimalNode()` RPC returns a valid node name

### 6. GreenScale Controller Running
Verifies the GreenScale controller pod is running.

**Expected**:
- Controller pod exists in `greenscale` namespace
- Pod status is `Running`

### 7. Deploy and Schedule Customer Pod
Creates a test pod in the customer namespace and verifies it gets scheduled.

**Expected**:
- Pod is created successfully
- Pod gets assigned to a node within 60 seconds
- Scheduling events are recorded

### 8. Node Power Management
Verifies node power management endpoints are accessible.

**Expected**:
- Can query node power state via PMS
- Power management endpoints respond correctly

### 9. GreenScale Services Health
Checks all GreenScale services are running.

**Expected**: All of these pods are in `Running` state:
- decision-engine
- consolidation-engine
- sustainability-signals
- power-management-service
- greenscale-controller
- predictive-scaling-engine

### 10. Customer Workloads Deployed
Verifies test workloads can be deployed to the customer namespace.

**Expected**:
- Pods, Deployments, and Jobs can be created in `customer` namespace
- Resources are visible via Kubernetes API

## Test Results

Tests output colored results:
- ✓ **PASS** (green) - Test succeeded
- ✗ **FAIL** (red) - Test failed with error message

Example output:
```
╔════════════════════════════════════════════════════════════════╗
║   GreenScale Customer Deployment Integration Tests            ║
╚════════════════════════════════════════════════════════════════╝

Running test: 1. Customer namespace exists
  → Customer namespace found
✓ PASS 1. Customer namespace exists (0.12s)

Running test: 2. Customer namespace resource quota
  → Resource quota found: customer-quota
  → Hard limits: {'requests.cpu': '16', 'requests.memory': '32Gi', ...}
✓ PASS 2. Customer namespace resource quota (0.08s)

...

╔════════════════════════════════════════════════════════════════╗
║   Test Summary                                                 ║
╚════════════════════════════════════════════════════════════════╝
✓ PASS 1. Customer namespace exists (0.12s)
✓ PASS 2. Customer namespace resource quota (0.08s)
✓ PASS 3. Power Management Service health (0.15s)
✓ PASS 4. Customer nodes registered in PMS (0.11s)
✓ PASS 5. Decision Engine gRPC endpoint (0.23s)
✓ PASS 6. GreenScale controller running (0.09s)
✓ PASS 7. Deploy and schedule customer pod (12.34s)
✓ PASS 8. Node power management (0.10s)
✓ PASS 9. GreenScale services health (0.14s)
✓ PASS 10. Customer workloads deployed (0.17s)

Total: 10 tests
Passed: 10
Success rate: 100.0%
```

## Troubleshooting

### ImportError: No module named 'kubernetes'

Install Python dependencies:
```bash
pip3 install kubernetes requests
```

### Connection refused to PMS

Ensure port forwarding is set up:
```bash
kubectl --kubeconfig ../../k3s-kubeconfig.yaml -n greenscale \
    port-forward svc/power-management-service 8080:8000
```

### Customer namespace not found

Deploy the customer namespace:
```bash
kubectl --kubeconfig ../../k3s-kubeconfig.yaml \
    apply -f ../../deploy/k8s/customer-namespace.yaml
```

### No customer nodes registered

Run the customer node initialization script:
```bash
cd ../../setup/customer-nodes
python3 init_customer_nodes.py --pms-url http://localhost:8080
```

### Tests timeout

Increase timeout values in test code or check that services are running:
```bash
kubectl --kubeconfig ../../k3s-kubeconfig.yaml get pods -n greenscale
```

### gRPC tests fail

If proto files are not compiled, tests will skip gRPC verification and focus on REST API tests. To enable gRPC tests, compile protos:

```bash
cd ../../pkg/decision_engine
python3 -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. decision_engine.proto
```

## Environment Variables

Tests can be configured via environment variables:

```bash
# Kubernetes config
export KUBECONFIG=/path/to/k3s-kubeconfig.yaml

# Service URLs
export PMS_URL=http://localhost:8080
export DECISION_ENGINE_ADDR=localhost:50051
export CONSOLIDATION_ENGINE_ADDR=localhost:50052

# Run tests
python3 test_customer_deployment.py
```

## CI/CD Integration

For automated testing in CI/CD pipelines:

```yaml
# Example GitHub Actions workflow
name: Integration Tests
on: [push, pull_request]

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v2

      - name: Set up Python
        uses: actions/setup-python@v2
        with:
          python-version: '3.10'

      - name: Install dependencies
        run: |
          pip install kubernetes requests grpcio grpcio-tools

      - name: Run integration tests
        run: |
          cd tests/integration
          ./run_customer_tests.sh
```

## Extending Tests

To add new tests:

1. Add a new test method to `CustomerDeploymentTest` class:
   ```python
   def test_my_new_feature(self):
       """Test XX: Verify my new feature."""
       # Test implementation
       assert condition, "Error message"
   ```

2. Add the test to the test runner in `run_all_tests()`:
   ```python
   self.run_test("XX. My new feature", self.test_my_new_feature)
   ```

3. Run tests to verify:
   ```bash
   python3 test_customer_deployment.py --verbose
   ```

## Related Documentation

- [Customer Deployment Guide](../../docs/CUSTOMER_DEPLOYMENT.md) - Complete guide for deploying customer workloads
- [SETUP.md](../../docs/SETUP.md) - Cluster setup and configuration
- [CLAUDE.md](../../CLAUDE.md) - Architecture overview and development guide

## Support

For issues or questions:
- Check test output with `--verbose` flag
- Review service logs: `kubectl logs -n greenscale <service-name>`
- Verify cluster state: `kubectl get all -A`
- Run health checks: `curl http://localhost:8080/health`
