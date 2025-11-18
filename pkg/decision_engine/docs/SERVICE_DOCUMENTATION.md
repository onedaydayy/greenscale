# Decision Engine - Technical Documentation

## Service Overview

**Service Name**: Decision Engine
**Type**: gRPC Server (Core Scheduling Service)
**Language**: Python 3.11+
**gRPC Port**: 50051
**Metrics Port**: 9000 (Prometheus)
**Namespace**: `greenscale`

### Purpose

The Decision Engine is the **core placement service** in GreenScale that makes optimal node selection decisions for Kubernetes workloads using a multi-factor energy-aware cost function. It evaluates all available nodes considering energy consumption, wake-up penalties, thermal efficiency, and carbon intensity to select the node that minimizes environmental impact while meeting resource requirements.

### Core Responsibilities

1. **Node Selection**: Choose optimal node for pod placement based on multi-factor cost function
2. **Capacity Verification**: Validate nodes have sufficient CPU/memory for workload
3. **Resource Tracking**: Query Kubernetes API for actual pod requests and node capacity
4. **Sustainability Integration**: Fetch carbon intensity and thermal data for cost calculation
5. **Metrics Export**: Expose Prometheus metrics for monitoring placement decisions
6. **Health Checking**: Provide gRPC health status for Kubernetes probes

---

## System Architecture

### Service Position in GreenScale

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         GreenScale Platform                             │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ┌──────────────────┐        ┌──────────────────┐                     │
│  │  GreenScale      │ ────▶  │ Decision Engine  │                     │
│  │  Controller      │  gRPC  │  (this service)  │                     │
│  │  Port: 8080      │        │  Port: 50051     │                     │
│  └──────────────────┘        └─────────┬────────┘                     │
│         │                              │                               │
│         │                              │ Queries:                      │
│         │                              │ - etcd (node metadata/state)  │
│         │                              │ - K8s API (capacity/requests) │
│         │                              │ - Sustainability Signals      │
│         │                              │ - Prometheus (utilization)    │
│         ▼                              ▼                               │
│  ┌──────────────────┐        ┌──────────────────┐                     │
│  │  Kubernetes API  │        │      etcd        │                     │
│  │  (node binding)  │        │  Port: 2379      │                     │
│  └──────────────────┘        └──────────────────┘                     │
│                                       ▲                                 │
│                              ┌────────┴────────┐                       │
│                              │                 │                       │
│                    ┌─────────┴──────┐  ┌──────┴──────────┐            │
│                    │ Sustainability │  │  Prometheus     │            │
│                    │    Signals     │  │  Port: 9090     │            │
│                    │  Port: 50053   │  └─────────────────┘            │
│                    └────────────────┘                                  │
└─────────────────────────────────────────────────────────────────────────┘
```

### Communication Patterns

| Direction | Protocol | Endpoint | Purpose |
|-----------|----------|----------|---------|
| **Inbound** | gRPC | `:50051` | Receive placement requests from greenscale-controller |
| **Inbound** | HTTP | `:9000/metrics` | Prometheus metrics scrape |
| **Outbound** | etcd v3 | `etcd.datastore.svc.cluster.local:2379` | Read node metadata/state |
| **Outbound** | Kubernetes API | In-cluster service account | Query node capacity and pod requests |
| **Outbound** | gRPC | `sustainability-signals.greenscale.svc.cluster.local:50053` | Fetch carbon/thermal data |
| **Outbound** | HTTP | `monitoring-kube-prometheus-prometheus.monitoring.svc:9090` | Query Prometheus metrics |

---

## Data Flow

### Complete Request/Response Flow

```
┌─────────────────────────────────────────────────────────────────────────┐
│ 1. Client Request (greenscale-controller)                               │
│    PodPlacementRequest(namespace, pod_name, resource_requests)          │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ gRPC: GetOptimalNode
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 2. Parse Resource Requirements                                          │
│    - Extract CPU: "2" → 2.0 cores, "500m" → 0.5 cores                   │
│    - Extract Memory: "4Gi" → 4.0 GB, "1024Mi" → 1.0 GB                  │
│    - Validate: cpu > 0, memory > 0                                      │
│    - Return: WorkloadRequirements(cpu_cores, memory_gb)                 │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ workload (cpu_cores, memory_gb)
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 3. Fetch All Registered Nodes (NodeManager.get_all_candidates)          │
│    For each node_id in etcd /greenscale/nodes/:                         │
│      a) GET /greenscale/nodes/{node_id}/metadata (etcd)                 │
│         → hardware specs, zone, location, hvac_zone                     │
│      b) GET /greenscale/nodes/{node_id}/state (etcd)                    │
│         → power_state (running/stopped)                                 │
│      c) IF power_state == "running":                                    │
│           - Query K8s API: node.status.capacity (actual CPU/memory)     │
│           - Query K8s API: sum(pod.resources.requests) on this node     │
│           - Check node.spec.unschedulable (cordon status)               │
│           - Check node.spec.taints (NoSchedule/NoExecute)               │
│           - Calculate: available = capacity - requests                  │
│         ELSE (stopped):                                                 │
│           - Use etcd capacity values                                    │
│           - available = total capacity (empty when powered on)          │
│      d) Return: NodeCandidate(node_id, power_state, cpu_cores,          │
│                                memory_gb, available_cpu, available_mem) │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ List[NodeCandidate]
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 4. Filter Candidates by Capacity                                        │
│    For each NodeCandidate:                                              │
│      IF running:                                                        │
│        valid = (available_cpu >= workload.cpu AND                       │
│                 available_memory >= workload.memory)                    │
│      ELSE (stopped):                                                    │
│        valid = (total_cpu >= workload.cpu AND                           │
│                 total_memory >= workload.memory)                        │
│    Return: valid_candidates (nodes that can fit workload)               │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ valid_candidates
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 5. Fetch Sustainability Signals (per-node)                              │
│    Build location_cache and hvac_zone_cache to minimize API calls:      │
│    For each unique location:                                            │
│      - gRPC: sustainability_signals.GetCarbonIntensity(location)        │
│      - Response: grams_co2_per_kwh                                      │
│      - Cache: location_cache[location] = carbon_intensity               │
│    For each unique hvac_zone:                                           │
│      - gRPC: sustainability_signals.GetThermalData(zone)                │
│      - Response: temperature_c, humidity_percent                        │
│      - Cache: hvac_zone_cache[hvac_zone] = temperature_c                │
│    Map to nodes:                                                        │
│      node_carbon_map[node_id] = location_cache[node.location]           │
│      node_thermal_map[node_id] = hvac_zone_cache[node.hvac_zone]        │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ node_carbon_map, node_thermal_map
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 6. Calculate Cost for Each Valid Candidate                              │
│    For each node in valid_candidates:                                   │
│      temperature_c = node_thermal_map.get(node.node_id)                 │
│      carbon_gco2 = node_carbon_map.get(node.node_id)                    │
│                                                                          │
│      # Energy cost (watts)                                              │
│      cpu_fraction = workload.cpu / node.cpu_cores                       │
│      mem_fraction = workload.memory / node.memory_gb                    │
│      E_cost = idle_power + (cpu_fraction × 50W) + (mem_fraction × 20W)  │
│                                                                          │
│      # Wake-up penalty                                                  │
│      W_cost = 1000.0 if power_state == "stopped" else 0.0               │
│                                                                          │
│      # Thermal cost (°C)                                                │
│      T_cost = temperature_c (15-30°C range)                             │
│                                                                          │
│      # Renewable penalty (normalized carbon)                            │
│      R_cost = carbon_gco2 / 10.0                                        │
│                                                                          │
│      # Total cost (weighted sum)                                        │
│      total_cost = (1.0 × E_cost) + (1.0 × W_cost) +                     │
│                   (0.5 × T_cost) + (0.5 × R_cost)                       │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ List[(node, cost)]
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 7. Select Optimal Node                                                  │
│    optimal_node = argmin(costs)  # Node with minimum total cost         │
│    reason = f"cost-optimal ({num_candidates} candidates), "             │
│             f"state={power_state}, zone={zone}, "                       │
│             f"temp={temperature_c}°C, carbon={carbon_gco2}gCO2/kWh"     │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ optimal_node, reason
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 8. Return Response                                                      │
│    NodePlacementResponse(node_name=optimal_node.node_id, reason=reason) │
└─────────────────────────────────────────────────────────────────────────┘
```

### Timing Characteristics

- **Parse Request**: ~1ms
- **Fetch Nodes from etcd**: ~10-50ms (depends on node count)
- **Query K8s API**: ~20-100ms per node (capacity + pod requests)
- **Sustainability Signals**: ~10-30ms (cached per unique location/zone)
- **Cost Calculation**: ~1-5ms (vectorized NumPy)
- **Total Latency**: **100-300ms** for 3-5 nodes, **200-500ms** for 10+ nodes

---

## API Specifications

### gRPC API (decision_engine.proto)

#### Service Definition

```protobuf
service DecisionEngine {
  rpc GetOptimalNode (PodPlacementRequest) returns (NodePlacementResponse);
}
```

#### GetOptimalNode RPC

**Request: `PodPlacementRequest`**

```protobuf
message PodPlacementRequest {
  string namespace = 1;          // Kubernetes namespace (e.g., "default")
  string pod_name = 2;           // Pod name (e.g., "nginx-pod-123")
  map<string, string> labels = 3;          // Pod labels (currently unused)
  map<string, string> resource_requests = 4;  // Required resources
}
```

**`resource_requests` Format**:

| Key | Example Values | Parsed To |
|-----|---------------|-----------|
| `cpu` | `"2"`, `"500m"`, `"1000m"`, `"0.5"` | Cores (float) |
| `memory` | `"4Gi"`, `"1024Mi"`, `"4G"`, `"4096M"` | GB (float) |

**Response: `NodePlacementResponse`**

```protobuf
message NodePlacementResponse {
  string node_name = 1;  // Selected node ID (e.g., "k3s-agent1")
  string reason = 2;     // Human-readable placement reason
}
```

**`reason` Format Example**:
```
cost-optimal (3 candidates), state=running, zone=zone-a, location=US, temp=20.5°C, carbon=385.2gCO2/kWh
```

#### Error Codes

| gRPC Status | Condition | Details |
|-------------|-----------|---------|
| `INVALID_ARGUMENT` | Invalid resource format | "Invalid resource requirements: cpu must be > 0" |
| `FAILED_PRECONDITION` | No nodes registered | "No nodes available in cluster" |
| `RESOURCE_EXHAUSTED` | No capacity | "Insufficient cluster capacity for workload (cpu=4, mem=8GB)" |
| `INTERNAL` | etcd/K8s API failure | "Failed to fetch node data: connection refused" |
| `OK` | Success | Node selected successfully |

---

## Configuration

### Environment Variables

| Variable | Type | Default | Required | Description |
|----------|------|---------|----------|-------------|
| `PORT` | int | `50051` | No | gRPC server port |
| `METRICS_PORT` | int | `9000` | No | Prometheus metrics HTTP port |
| `ETCD_ENDPOINTS` | string | `etcd.datastore.svc.cluster.local:2379` | Yes | etcd server address |
| `PROMETHEUS_BASE_URL` | string | `http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090` | No | Prometheus API base URL |
| `SUSTAINABILITY_SIGNALS_ADDR` | string | `sustainability-signals.greenscale.svc.cluster.local:50053` | No | Sustainability signals gRPC address |
| `WEIGHT_ENERGY` | float | `1.0` | No | Energy cost weight in cost function |
| `WEIGHT_WAKEUP` | float | `1.0` | No | Wake-up penalty weight |
| `WEIGHT_THERMAL` | float | `0.5` | No | Thermal cost weight |
| `WEIGHT_RENEWABLE` | float | `0.5` | No | Renewable penalty weight |
| `CPU_POWER_DELTA_WATTS` | float | `50.0` | No | Dynamic CPU power per core (watts) |
| `MEM_POWER_DELTA_WATTS` | float | `20.0` | No | Dynamic memory power per GB (watts) |
| `WAKEUP_PENALTY_VALUE` | float | `1000.0` | No | Penalty for booting stopped node |

### Kubernetes Service Account

**Required Permissions** (RBAC):

```yaml
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRole
metadata:
  name: decision-engine-role
rules:
- apiGroups: [""]
  resources: ["nodes"]
  verbs: ["get", "list"]
- apiGroups: [""]
  resources: ["pods"]
  verbs: ["list"]
```

**Why**: Decision engine needs to:
- Read node capacity (`nodes.get`, `nodes.list`)
- Query pod resource requests (`pods.list`)

---

## Internal Algorithms

### Multi-Factor Cost Function

Implemented in `decision_logic.py:calculate_total_cost()`:

```python
Cost(N_i) = w_e × E_cost + w_w × W_cost + w_t × T_cost + w_r × R

where:
  w_e = WEIGHT_ENERGY        (default: 1.0)
  w_w = WEIGHT_WAKEUP        (default: 1.0)
  w_t = WEIGHT_THERMAL       (default: 0.5)
  w_r = WEIGHT_RENEWABLE     (default: 0.5)
```

#### 1. Energy Cost (E_cost)

**Purpose**: Estimate power consumption if workload runs on this node

**Formula**:
```python
cpu_fraction = workload.cpu_cores / node.cpu_cores
mem_fraction = workload.memory_gb / node.memory_gb

E_cost = idle_power_watts +
         (cpu_fraction × CPU_POWER_DELTA_WATTS) +
         (mem_fraction × MEM_POWER_DELTA_WATTS)

# Default values:
# idle_power_watts: From node metadata (e.g., 50W for VM, 150W for physical)
# CPU_POWER_DELTA_WATTS = 50.0 (additional power per core)
# MEM_POWER_DELTA_WATTS = 20.0 (additional power per GB)
```

**Example**:
- Node: 4 cores, 8GB, 100W idle
- Workload: 2 cores, 4GB
- cpu_fraction = 2/4 = 0.5
- mem_fraction = 4/8 = 0.5
- E_cost = 100 + (0.5 × 50) + (0.5 × 20) = **135 watts**

#### 2. Wake-up Penalty (W_cost)

**Purpose**: Discourage booting powered-off nodes (boot energy + delay)

**Formula**:
```python
W_cost = WAKEUP_PENALTY_VALUE  if power_state == "stopped"
         0.0                   if power_state == "running"

# Default: WAKEUP_PENALTY_VALUE = 1000.0
```

**Rationale**: Large penalty (1000.0) makes stopped nodes unattractive unless all running nodes are full.

#### 3. Thermal Cost (T_cost)

**Purpose**: Prefer cooler HVAC zones (better cooling efficiency)

**Formula**:
```python
T_cost = temperature_c  # Direct temperature value (15-30°C range)

# Fetched from sustainability_signals.GetThermalData(hvac_zone)
# Higher temperature = higher cost
```

**Example**:
- hvac-zone-1: 20°C → T_cost = 20.0
- hvac-zone-3: 26°C → T_cost = 26.0
- **Result**: Zone-1 preferred (lower thermal cost)

#### 4. Renewable Penalty (R_cost)

**Purpose**: Prefer times/locations with cleaner grid energy

**Formula**:
```python
R_cost = carbon_intensity_gco2_per_kwh / 10.0

# Fetched from sustainability_signals.GetCarbonIntensity(location)
# Typical range: 100-600 gCO2/kWh → 10-60 penalty units
```

**Example**:
- Location "US": 408 gCO2/kWh → R_cost = 40.8
- Location "FR": 91 gCO2/kWh → R_cost = 9.1
- **Result**: France preferred (lower carbon penalty)

### Node Selection Algorithm

Implemented in `decision_logic.py:select_optimal_node()`:

```python
def select_optimal_node(candidates, workload, weights, thermal_map, carbon_map):
    costs = []
    for node in candidates:
        temp = thermal_map.get(node.node_id)
        carbon = carbon_map.get(node.node_id)
        cost = calculate_total_cost(node, workload, weights, temp, carbon)
        costs.append(cost)

    min_idx = np.argmin(costs)  # Find minimum cost index
    return candidates[min_idx]
```

**Time Complexity**: O(n) where n = number of valid candidates

---

## Prometheus Metrics

### Exposed Metrics

Available at `:9000/metrics`:

#### Counter Metrics

```prometheus
# Total RPC requests
decision_engine_rpc_requests_total{method="GetOptimalNode"} 1234

# Total RPC errors
decision_engine_rpc_errors_total{method="GetOptimalNode"} 5
```

#### Histogram Metrics

```prometheus
# RPC latency (seconds)
decision_engine_rpc_latency_seconds_bucket{method="GetOptimalNode",le="0.1"} 850
decision_engine_rpc_latency_seconds_bucket{method="GetOptimalNode",le="0.5"} 1200
decision_engine_rpc_latency_seconds_bucket{method="GetOptimalNode",le="1.0"} 1230
decision_engine_rpc_latency_seconds_sum{method="GetOptimalNode"} 245.3
decision_engine_rpc_latency_seconds_count{method="GetOptimalNode"} 1234
```

#### Gauge Metrics

```prometheus
# Last observed carbon intensity (gCO2/kWh)
decision_engine_last_carbon_g_per_kwh 385.2

# Last observed zone temperature (°C)
decision_engine_last_zone_temperature_c 20.5

# Cluster CPU utilization (0-1 ratio)
decision_engine_cluster_cpu_utilization_ratio 0.42

# Cluster memory utilization (0-1 ratio)
decision_engine_cluster_memory_utilization_ratio 0.38
```

### Useful PromQL Queries

**Average decision latency (P50, P95, P99)**:
```promql
histogram_quantile(0.50, rate(decision_engine_rpc_latency_seconds_bucket[5m]))
histogram_quantile(0.95, rate(decision_engine_rpc_latency_seconds_bucket[5m]))
histogram_quantile(0.99, rate(decision_engine_rpc_latency_seconds_bucket[5m]))
```

**Error rate percentage**:
```promql
rate(decision_engine_rpc_errors_total[5m]) / rate(decision_engine_rpc_requests_total[5m]) * 100
```

**Request rate (QPS)**:
```promql
rate(decision_engine_rpc_requests_total[1m])
```

**Alert: High error rate**:
```promql
rate(decision_engine_rpc_errors_total[5m]) / rate(decision_engine_rpc_requests_total[5m]) > 0.05
```

---

## Error Handling

### etcd Connection Failures

**Scenario**: etcd is unreachable at startup or during request

**Behavior**:
- **Startup**: Service starts but logs warning, waits for etcd
- **Runtime**: Returns `INTERNAL` error to client with details
- **Retry**: Client (greenscale-controller) should retry request

**Diagnosis**:
```bash
# Check etcd connectivity from decision-engine pod
kubectl -n greenscale exec -it <decision-engine-pod> -- sh
nc -zv etcd.datastore.svc.cluster.local 2379
```

### Kubernetes API Failures

**Scenario**: Cannot query node capacity or pod requests

**Behavior**:
- Falls back to etcd registered capacity values
- Logs warning: "Failed to query k8s capacity for {node_id}"
- Continues with scheduling (fail-open for availability)

**Impact**: May cause over-subscription if etcd values are outdated

### Sustainability Signals Failures

**Scenario**: Cannot fetch carbon/thermal data

**Behavior**:
- Continues with cost calculation using fallback values
- Logs warning: "Failed to fetch sustainability signals"
- Uses default values:
  - Carbon: Location-based defaults (US=408 gCO2/kWh)
  - Thermal: Zone-based defaults (zone-a=20°C)

**Impact**: Sub-optimal placement (but functional)

### No Nodes Available

**Scenario**: No nodes registered in etcd

**Response**:
```json
{
  "error": {
    "code": "FAILED_PRECONDITION",
    "message": "No nodes available in cluster"
  }
}
```

**Resolution**: Register nodes via Power Management Service

### Insufficient Capacity

**Scenario**: All nodes are full (cannot fit workload)

**Response**:
```json
{
  "error": {
    "code": "RESOURCE_EXHAUSTED",
    "message": "Insufficient cluster capacity for workload (cpu=4, mem=8GB)"
  }
}
```

**Resolution**:
- Wait for existing pods to complete
- Power on additional nodes
- Scale down workload resource requests

---

## Deployment

### Kubernetes Deployment

Defined in `deploy/k8s/k8s-greenscale.yaml`:

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: decision-engine
  namespace: greenscale
spec:
  replicas: 1  # Single replica (stateless service)
  selector:
    matchLabels:
      app: decision-engine
  template:
    metadata:
      labels:
        app: decision-engine
    spec:
      serviceAccountName: decision-engine-sa
      containers:
      - name: decision-engine
        image: greenscale/decision-engine:dev
        imagePullPolicy: Never
        env:
        - name: ETCD_ENDPOINTS
          value: "etcd.datastore.svc.cluster.local:2379"
        - name: PROMETHEUS_BASE_URL
          value: "http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090"
        - name: SUSTAINABILITY_SIGNALS_ADDR
          value: "sustainability-signals.greenscale.svc.cluster.local:50053"
        - name: WEIGHT_ENERGY
          value: "1.0"
        - name: WEIGHT_WAKEUP
          value: "1.0"
        - name: WEIGHT_THERMAL
          value: "0.5"
        - name: WEIGHT_RENEWABLE
          value: "0.5"
        ports:
        - containerPort: 50051
          name: grpc
        - containerPort: 9000
          name: metrics
        livenessProbe:
          grpc:
            port: 50051
          initialDelaySeconds: 10
          periodSeconds: 10
        readinessProbe:
          grpc:
            port: 50051
          initialDelaySeconds: 5
          periodSeconds: 5
        resources:
          requests:
            memory: "128Mi"
            cpu: "100m"
          limits:
            memory: "512Mi"
            cpu: "500m"
---
apiVersion: v1
kind: Service
metadata:
  name: decision-engine
  namespace: greenscale
spec:
  selector:
    app: decision-engine
  ports:
  - name: grpc
    port: 50051
    targetPort: 50051
  - name: metrics
    port: 9000
    targetPort: 9000
```

### Resource Requirements

**Measured Resource Usage**:
- **CPU**: ~50-100 mCPU (idle), ~200-400 mCPU (peak during requests)
- **Memory**: ~80-150 MB RSS
- **Network**: ~5-10 KB per request (depends on node count)

**Recommended Limits**:
- **CPU Request**: 100m (guaranteed)
- **CPU Limit**: 500m (burst capacity)
- **Memory Request**: 128Mi (guaranteed)
- **Memory Limit**: 512Mi (OOM protection)

---

## Testing

### Unit Testing

**Test cost function**:
```python
from decision_logic import (
    NodeCandidate, WorkloadRequirements, CostWeights,
    calculate_energy_cost, calculate_total_cost
)

node = NodeCandidate(
    node_id="test-node",
    power_state="running",
    cpu_cores=4,
    memory_gb=8,
    idle_power_watts=100,
    zone="zone-a",
    available_cpu_cores=2.0,
    available_memory_gb=4.0,
)

workload = WorkloadRequirements(cpu_cores=2.0, memory_gb=4.0)
weights = CostWeights()

e_cost = calculate_energy_cost(node, workload, weights)
assert e_cost == 100 + (0.5 × 50) + (0.5 × 20)  # 135W
```

### Integration Testing

**Test gRPC endpoint**:
```bash
# 1. Start service locally
cd pkg/decision_engine
export ETCD_ENDPOINTS=localhost:2379
python server.py

# 2. Send test request
grpcurl -plaintext \
  -import-path . \
  -proto decision_engine.proto \
  -d '{
    "namespace": "default",
    "pod_name": "test-pod",
    "resource_requests": {"cpu": "2", "memory": "4Gi"}
  }' \
  localhost:50051 \
  decisionengine.DecisionEngine/GetOptimalNode

# Expected response:
{
  "nodeName": "k3s-agent1",
  "reason": "cost-optimal (3 candidates), state=running, zone=zone-a, temp=20.5°C, carbon=385.2gCO2/kWh"
}
```

### Load Testing

**Simulate high request rate**:
```bash
# Use ghz for gRPC load testing
ghz --insecure \
  --proto decision_engine.proto \
  --call decisionengine.DecisionEngine/GetOptimalNode \
  -d '{
    "namespace": "default",
    "pod_name": "load-test-{{.RequestNumber}}",
    "resource_requests": {"cpu": "1", "memory": "2Gi"}
  }' \
  -n 1000 \
  -c 10 \
  localhost:50051

# Expected throughput: 50-100 RPS
# Expected P95 latency: < 500ms
```

---

## Troubleshooting

### Service Won't Start

**Error**: `Failed to connect to etcd`

**Diagnosis**:
```bash
# Check etcd pod status
kubectl -n datastore get pods -l app=etcd

# Test etcd connectivity
kubectl -n greenscale run -it --rm debug \
  --image=gcr.io/etcd-development/etcd:v3.5.15 \
  --restart=Never -- \
  etcdctl --endpoints=etcd.datastore.svc.cluster.local:2379 endpoint health
```

**Solution**:
- Ensure etcd is running and healthy
- Verify `ETCD_ENDPOINTS` environment variable is correct
- Check network policies allow greenscale → datastore communication

---

### "No nodes available in cluster"

**Error**: All requests return `FAILED_PRECONDITION`

**Diagnosis**:
```bash
# Check if nodes are registered in etcd
kubectl -n datastore exec -it <etcd-pod> -- \
  etcdctl get --prefix /greenscale/nodes/

# Expected output: JSON metadata for each node
```

**Solution**:
- Register nodes using Power Management Service `/register_node` API
- Verify etcd write permissions
- Check PMS logs for registration errors

---

### "Insufficient cluster capacity"

**Error**: Returns `RESOURCE_EXHAUSTED` for all workloads

**Diagnosis**:
```bash
# Check decision-engine logs for capacity details
kubectl -n greenscale logs -l app=decision-engine | grep "Filtered out"

# Query Kubernetes API for actual node capacity
kubectl get nodes -o json | jq '.items[] | {name: .metadata.name, capacity: .status.capacity, allocatable: .status.allocatable}'
```

**Root Causes**:
1. **All nodes are full**: Existing pods consuming all resources
2. **Capacity mismatch**: etcd values differ from K8s API values
3. **Reserved capacity**: K8s reserves resources for system pods

**Solution**:
- Power on additional nodes
- Reduce workload resource requests
- Investigate capacity mismatches (compare etcd vs K8s API)

---

### High Latency (> 1 second)

**Diagnosis**:
```bash
# Check latency histogram
curl http://localhost:9000/metrics | grep decision_engine_rpc_latency

# Query Prometheus for P95 latency
curl 'http://prometheus:9090/api/v1/query?query=histogram_quantile(0.95, rate(decision_engine_rpc_latency_seconds_bucket[5m]))'
```

**Common Causes**:
1. **Slow etcd**: etcd under heavy load or network latency
2. **Slow K8s API**: Many pods or nodes in cluster
3. **Slow sustainability signals**: WattTime API timeout

**Solution**:
- Scale up etcd replicas
- Optimize K8s API queries (add caching)
- Implement timeout/circuit breaker for sustainability signals

---

### Sustainability Signals Always Failing

**Warning**: Logs show "Failed to fetch sustainability signals" repeatedly

**Diagnosis**:
```bash
# Check sustainability-signals service
kubectl -n greenscale get pods -l app=sustainability-signals

# Test gRPC connectivity
grpcurl -plaintext \
  sustainability-signals.greenscale.svc.cluster.local:50053 \
  list

# Expected output: SustainabilitySignals service definition
```

**Impact**: Decision engine uses fallback values (still functional)

**Solution**:
- Ensure sustainability-signals pod is running
- Check service DNS resolution
- Verify gRPC port 50053 is accessible

---

## Performance Characteristics

### Request Latency Breakdown

For a typical request with 3 nodes:

| Step | Duration | Description |
|------|----------|-------------|
| Parse request | 1ms | Extract CPU/memory from resource_requests |
| Fetch nodes from etcd | 30ms | 3 nodes × 10ms per node (metadata + state) |
| Query K8s API | 60ms | 3 nodes × 20ms per node (capacity + pod requests) |
| Filter candidates | 2ms | Capacity check for 3 nodes |
| Fetch sustainability signals | 25ms | 2 unique locations + 2 unique HVAC zones |
| Calculate costs | 3ms | Cost function for 3 nodes (vectorized) |
| **Total** | **~120ms** | End-to-end latency |

### Scalability

**Node Count Impact**:
- **5 nodes**: ~150ms latency
- **10 nodes**: ~250ms latency
- **20 nodes**: ~450ms latency

**Scaling Formula**: `latency_ms ≈ 50 + (node_count × 20)`

**Bottleneck**: Kubernetes API queries (pod requests aggregation)

**Optimization**: Implement local cache for node capacity/requests (TTL: 30s)

---

## Production Considerations

### High Availability

**Current Design**: Single replica (stateless service)

**For Production HA**:
```yaml
spec:
  replicas: 3  # Multiple replicas for redundancy
  affinity:
    podAntiAffinity:
      preferredDuringSchedulingIgnoredDuringExecution:
      - weight: 100
        podAffinityTerm:
          labelSelector:
            matchLabels:
              app: decision-engine
          topologyKey: kubernetes.io/hostname
```

**Load Balancing**: Kubernetes Service distributes requests round-robin

**Failover Time**: ~5-10 seconds (K8s Service updates endpoint list)

### Monitoring Alerts

**Critical Alerts**:

```yaml
# High error rate
- alert: DecisionEngineHighErrorRate
  expr: rate(decision_engine_rpc_errors_total[5m]) / rate(decision_engine_rpc_requests_total[5m]) > 0.05
  for: 5m
  annotations:
    summary: "Decision Engine error rate > 5%"

# High latency
- alert: DecisionEngineHighLatency
  expr: histogram_quantile(0.95, rate(decision_engine_rpc_latency_seconds_bucket[5m])) > 1.0
  for: 5m
  annotations:
    summary: "Decision Engine P95 latency > 1s"

# Service down
- alert: DecisionEngineDown
  expr: up{job="decision-engine"} == 0
  for: 1m
  annotations:
    summary: "Decision Engine service is down"
```

---

## Related Documentation

- **Main README**: `pkg/decision_engine/README.md`
- **Power Management Service**: `pkg/power_management_service/README.md`
- **Sustainability Signals**: `pkg/sustainability_signals/README.md`
- **GreenScale Controller**: `cmd/greenscale-controller/README.md`
- **Project Overview**: `new_readme.md`
- **Full System Documentation**: `SERVICE_DOCUMENTATION.md`
