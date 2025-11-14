# Customer Deployment Guide

This guide explains how to deploy customer workloads on the GreenScale energy-aware Kubernetes cluster.

## Overview

The GreenScale architecture now supports dedicated customer namespaces with full energy-aware scheduling, power management, and consolidation capabilities. Customer VMs are treated as first-class citizen nodes in the cluster, with intelligent placement based on:

- **Carbon Intensity** - Prioritizes nodes in regions with lower gCO2/kWh
- **Thermal Data** - Avoids nodes in overheating HVAC zones
- **Resource Utilization** - Balances workload across available capacity
- **Power Management** - Automatically powers on/off nodes based on demand

## Architecture Flow

```
┌─────────────────────────────────────────────────────────────────────┐
│                        Customer Namespace                           │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐             │
│  │   Pod 1      │  │   Pod 2      │  │   Pod 3      │             │
│  │  (pending)   │  │  (pending)   │  │  (pending)   │             │
│  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘             │
└─────────┼──────────────────┼──────────────────┼────────────────────┘
          │                  │                  │
          └──────────────────┴──────────────────┘
                             │
                             ▼
          ┌─────────────────────────────────────┐
          │   GreenScale Controller (kopf)      │
          │   - Watches Pod creation            │
          │   - Filters customer namespace      │
          │   - Extracts resource requests      │
          └──────────┬──────────────────────────┘
                     │
                     ▼
          ┌─────────────────────────────────────┐
          │   Decision Engine (gRPC)            │
          │   - Queries sustainability signals  │
          │   - Queries Prometheus metrics      │
          │   - Calculates optimal node         │
          └──────────┬──────────────────────────┘
                     │
        ┌────────────┴────────────┐
        │                         │
        ▼                         ▼
┌───────────────┐       ┌────────────────────┐
│ Sustainability│       │   Prometheus       │
│    Signals    │       │   - Node CPU       │
│ - Carbon      │       │   - Node Memory    │
│ - Temperature │       │   - Availability   │
└───────────────┘       └────────────────────┘
        │
        └─────────────────┐
                          ▼
          ┌─────────────────────────────────────┐
          │   Power Management Service (REST)   │
          │   - Check node power state          │
          │   - Power on if stopped             │
          │   - Store state in etcd             │
          └──────────┬──────────────────────────┘
                     │
                     ▼
          ┌─────────────────────────────────────┐
          │   vmEngine (gRPC)                   │
          │   - multipass start {vm_name}       │
          │   - Actual VM power control         │
          └─────────────────────────────────────┘
                     │
                     ▼
          ┌─────────────────────────────────────┐
          │   Controller Binds Pod to Node      │
          │   - Kubernetes Binding API          │
          │   - Pod scheduled and running       │
          └─────────────────────────────────────┘
                     │
                     ▼
          ┌─────────────────────────────────────┐
          │   Consolidation Engine (async)      │
          │   - Periodic analysis (every 5min)  │
          │   - Migrate pods from low-util nodes│
          │   - Power down empty nodes          │
          └─────────────────────────────────────┘
```

## Quick Start

### 1. Deploy Customer Namespace

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/customer-namespace.yaml
```

This creates:
- `customer` namespace
- ResourceQuota (16 CPU, 32Gi RAM limit)
- LimitRange (default requests: 250m CPU, 256Mi RAM)

### 2. Register Customer Nodes

Customer nodes must be registered in the Power Management Service before they can receive workloads:

```bash
# Port-forward PMS
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale port-forward svc/power-management-service 8080:8000 &

# Register customer nodes
cd setup/customer-nodes
python3 init_customer_nodes.py --pms-url http://localhost:8080 --verbose
```

This registers 3 customer nodes:
- **customer-node-1**: 6 cores, 12GB RAM, France (low carbon)
- **customer-node-2**: 8 cores, 16GB RAM, Norway (very low carbon)
- **customer-node-3**: 4 cores, 8GB RAM, Australia (high carbon)

### 3. Deploy Customer Workloads

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/customer-test-workloads.yaml
```

This deploys:
- **customer-app-small**: 500m CPU, 256Mi RAM (CPU-bound)
- **customer-app-medium**: 1 CPU, 1Gi RAM (nginx web server)
- **customer-compute-large**: 3 replicas, 1.5 CPU, 2Gi RAM each (balanced workload)
- **customer-batch-job**: 2 parallel jobs, 2 CPU, 3Gi RAM (batch processing)

### 4. Verify Deployment

```bash
# Check pod status
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n customer -o wide

# Check which nodes pods were scheduled to
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n customer -o custom-columns=NAME:.metadata.name,NODE:.spec.nodeName,STATUS:.status.phase

# Check controller logs to see placement decisions
kubectl --kubeconfig k3s-kubeconfig.yaml logs -n greenscale deploy/greenscale-controller -f
```

## Running Tests

### Automated Test Suite

A comprehensive integration test suite verifies the entire deployment:

```bash
cd tests/integration
./run_customer_tests.sh
```

This will:
1. Check prerequisites (kubectl, python3, dependencies)
2. Set up port forwarding to PMS
3. Deploy customer namespace
4. Register customer nodes
5. Deploy test workloads
6. Run 10 integration tests
7. Report results

### Manual Testing

You can also run tests manually:

```bash
# Run integration tests only
cd tests/integration
python3 test_customer_deployment.py \
    --kubeconfig ../../k3s-kubeconfig.yaml \
    --pms-url http://localhost:8080 \
    --verbose
```

## Test Coverage

The test suite covers:

1. **Namespace Configuration**
   - Customer namespace exists
   - ResourceQuota configured
   - LimitRange configured

2. **Infrastructure Health**
   - Power Management Service health
   - Customer nodes registered in PMS
   - All GreenScale services running

3. **Scheduling**
   - Decision Engine gRPC endpoint
   - GreenScale controller running
   - Pod placement and node assignment

4. **Power Management**
   - Node power state tracking
   - Power on/off endpoints accessible
   - vmEngine integration

5. **Workload Deployment**
   - Pods can be created in customer namespace
   - Deployments scale correctly
   - Jobs run to completion

## Observability

### Monitor Pod Scheduling

Watch controller logs to see placement decisions in real-time:

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml logs -n greenscale deploy/greenscale-controller -f
```

Example output:
```
[2025-11-14 10:23:45] Pod customer/customer-app-small is pending scheduling
[2025-11-14 10:23:45] Requesting placement from Decision Engine
[2025-11-14 10:23:46] Decision Engine selected: customer-node-1 (reason: Lowest carbon intensity and available capacity)
[2025-11-14 10:23:46] Checking power state for customer-node-1
[2025-11-14 10:23:46] Node customer-node-1 is stopped, powering on...
[2025-11-14 10:23:47] Successfully powered on customer-node-1
[2025-11-14 10:23:47] Binding pod to customer-node-1
[2025-11-14 10:23:47] Successfully bound customer/customer-app-small to customer-node-1
```

### Check Node Metrics

View node utilization in Prometheus:

```bash
# Port-forward Prometheus
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring port-forward svc/monitoring-kube-prometheus-prometheus 9090:9090

# Open http://localhost:9090 and query:
# greenscale_node_cpu_utilization_percent{node_id=~"customer-.*"}
# greenscale_node_memory_utilization_percent{node_id=~"customer-.*"}
```

### View Consolidation Activity

Check consolidation engine logs:

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml logs -n greenscale deploy/consolidation-engine -f
```

Example consolidation event:
```
[2025-11-14 10:30:00] Starting consolidation analysis
[2025-11-14 10:30:01] Low utilization nodes: [customer-node-3]
[2025-11-14 10:30:01] High utilization nodes: [customer-node-1, customer-node-2]
[2025-11-14 10:30:01] Carbon intensity: customer-node-1=60, customer-node-2=20, customer-node-3=700 gCO2/kWh
[2025-11-14 10:30:01] Planning consolidation: customer-node-3 -> customer-node-2
[2025-11-14 10:30:02] Cordoning customer-node-3
[2025-11-14 10:30:02] Evicting 2 pods from customer-node-3
[2025-11-14 10:30:15] All pods rescheduled, powering down customer-node-3
[2025-11-14 10:30:16] Estimated energy saved: 0.14 kWh, cost saved: $0.017
```

## Customer Node Configuration

### Node Metadata

Each customer node is registered with:

```python
{
    "node_id": "customer-node-1",              # Unique identifier
    "multipass_vm_name": "customer-node-1",    # VM name for vmEngine
    "zone": "zone-customer-a",                  # Kubernetes zone label
    "location": "FR",                           # Country code for carbon intensity
    "hvac_zone": "datacenter-D-row-1",         # HVAC zone for thermal data
    "hardware": {
        "cpu_cores": 6,                         # CPU capacity
        "memory_gb": 12,                        # RAM capacity
        "disk_gb": 80,                          # Disk capacity
        "power_draw_watts": 180,                # Power consumption
        "boot_time_seconds": 35                 # Boot time estimate
    }
}
```

### Adding New Customer Nodes

To add a new customer node:

1. **Create the Multipass VM**:
   ```bash
   multipass launch --name customer-node-4 --cpus 8 --memory 16G --disk 100G
   ```

2. **Join it to the k3s cluster**:
   ```bash
   # Get join token from master
   multipass exec k3s-master -- sudo k3s token create

   # Join as agent
   multipass exec customer-node-4 -- bash -c "curl -sfL https://get.k3s.io | K3S_URL=https://k3s-master:6443 K3S_TOKEN=<token> sh -"
   ```

3. **Register with PMS**:
   ```bash
   curl -X POST http://localhost:8080/nodes \
     -H "Content-Type: application/json" \
     -d '{
       "node_id": "customer-node-4",
       "multipass_vm_name": "customer-node-4",
       "zone": "zone-customer-d",
       "location": "SE",
       "hvac_zone": "datacenter-D-row-4",
       "hardware": {
         "cpu_cores": 8,
         "memory_gb": 16,
         "disk_gb": 100,
         "power_draw_watts": 200,
         "boot_time_seconds": 40
       }
     }'
   ```

4. **Verify registration**:
   ```bash
   curl http://localhost:8080/nodes/customer-node-4
   ```

## Troubleshooting

### Pod stuck in Pending

Check controller logs:
```bash
kubectl --kubeconfig k3s-kubeconfig.yaml logs -n greenscale deploy/greenscale-controller
```

Common issues:
- Controller not running
- Decision Engine unreachable
- No nodes have sufficient resources
- All nodes are powered off

### Pod scheduled but not starting

Check node status:
```bash
kubectl --kubeconfig k3s-kubeconfig.yaml get nodes
kubectl --kubeconfig k3s-kubeconfig.yaml describe node <node-name>
```

Common issues:
- Node is NotReady (still booting)
- Image pull errors
- Resource limits exceeded

### Node not powering on

Check PMS logs:
```bash
kubectl --kubeconfig k3s-kubeconfig.yaml logs -n greenscale deploy/power-management-service
```

Common issues:
- vmEngine unreachable (check host IP in PMS_VMENGINE_ADDR)
- Multipass VM doesn't exist
- Node not registered in PMS

### Tests failing

Run with verbose logging:
```bash
cd tests/integration
python3 test_customer_deployment.py --kubeconfig ../../k3s-kubeconfig.yaml --verbose
```

Check:
- All GreenScale services are running
- PMS is accessible
- Customer nodes are registered
- Kubernetes API server is reachable

## Best Practices

1. **Resource Requests**: Always specify resource requests/limits in pod specs for accurate placement decisions

2. **Node Labels**: Use node labels to group customer nodes by workload type:
   ```bash
   kubectl label node customer-node-1 workload-type=compute-intensive
   ```

3. **Monitoring**: Set up Grafana dashboards to track:
   - Customer pod scheduling latency
   - Node utilization trends
   - Energy savings from consolidation
   - Carbon intensity trends

4. **Scaling**: Configure HorizontalPodAutoscaler for customer deployments:
   ```yaml
   apiVersion: autoscaling/v2
   kind: HorizontalPodAutoscaler
   metadata:
     name: customer-compute-hpa
     namespace: customer
   spec:
     scaleTargetRef:
       apiVersion: apps/v1
       kind: Deployment
       name: customer-compute-large
     minReplicas: 2
     maxReplicas: 10
     metrics:
     - type: Resource
       resource:
         name: cpu
         target:
           type: Utilization
           averageUtilization: 70
   ```

5. **Cost Tracking**: Query consolidation metrics to track savings:
   ```promql
   # Energy saved in last 24h
   increase(consolidation_engine_energy_saved_kwh[24h])

   # Cost saved in last 24h
   increase(consolidation_engine_cost_saved_usd[24h])
   ```

## Next Steps

- Configure custom consolidation thresholds via environment variables
- Integrate with CI/CD for automated customer workload deployment
- Set up alerts for high carbon intensity periods
- Implement custom scheduling policies using pod annotations
- Create Grafana dashboards for customer namespace metrics

## Support

For issues or questions:
- Check logs: `kubectl logs -n greenscale <service-name>`
- Review events: `kubectl get events -n customer --sort-by='.lastTimestamp'`
- Run diagnostics: `./tests/integration/run_customer_tests.sh`
