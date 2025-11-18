# Consolidation Engine - Technical Service Documentation

## Service Overview

**Service Name:** Consolidation Engine
**Type:** gRPC Service
**Language:** Python 3.11+
**Framework:** gRPC (Protocol Buffers)
**Ports:**
- 50052 (gRPC)
- 9000 (Prometheus Metrics)
**Namespace:** `greenscale`

### Purpose
Performs automated workload consolidation to reduce cluster energy consumption by analyzing resource utilization, migrating pods from underutilized nodes, powering down idle infrastructure, and tracking energy/cost savings. Integrates with sustainability signals for carbon-aware and thermal-aware consolidation decisions.

### Core Responsibilities
- Periodically analyze cluster utilization (every 300s by default)
- Identify underutilized nodes as consolidation candidates
- Migrate pods from source nodes to target nodes using Kubernetes eviction API
- Power down evacuated nodes via Power Management Service
- Apply zone-aware thermal optimization using HVAC data
- Track energy savings (kWh) and cost reduction (USD)
- Coordinate with Decision Engine to prevent scheduling conflicts
- Expose comprehensive Prometheus metrics for monitoring

---

## System Architecture

### Service Dependencies

**Outbound Dependencies:**

1. **Kubernetes API Server** (Required)
   - **Purpose:** Pod migration, node management
   - **Endpoint:** In-cluster via service account
   - **Operations:**
     - `list_node()` - Get all cluster nodes
     - `list_pod_for_all_namespaces()` - Get all pods
     - `patch_node()` - Cordon/uncordon nodes, apply taints
     - `create_namespaced_pod_eviction()` - Evict pods gracefully
   - **RBAC Required:** nodes (get, list, patch), pods (get, list, delete), pods/eviction (create)

2. **Power Management Service** (Required)
   - **Protocol:** REST (HTTP)
   - **Endpoint:** `http://power-management-service.greenscale.svc.cluster.local:8000` (K8s) or `http://localhost:8080` (local)
   - **Operations:**
     - `POST /nodes/{node_id}/power-off` - Power down node
     - `GET /health` - Health check
   - **Fallback:** Graceful degradation if PMS unavailable (consolidation continues without power down)

3. **Sustainability Signals** (Required)
   - **Protocol:** gRPC
   - **Endpoint:** `sustainability-signals.greenscale.svc.cluster.local:50053`
   - **Operations:**
     - `GetCarbonIntensity(location)` - Query carbon intensity
     - `GetThermalData(zone)` - Query HVAC temperature/humidity
   - **Fallback:** Uses default values if unavailable

4. **Prometheus** (Optional)
   - **Protocol:** HTTP (PromQL queries)
   - **Endpoint:** `http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090`
   - **Purpose:** Query cluster utilization metrics
   - **Queries:**
     - CPU utilization: `1 - avg(rate(node_cpu_seconds_total{mode="idle"}[5m]))`
     - Memory utilization: `1 - sum(node_memory_MemAvailable_bytes) / sum(node_memory_MemTotal_bytes)`

**Inbound Dependencies:**

1. **Control Panel** (Optional)
   - **Protocol:** gRPC
   - **Calls:** `TriggerConsolidation()` - Manual consolidation trigger

2. **Decision Engine** (Optional)
   - **Protocol:** gRPC
   - **Calls:** `NotifyPlacement()` - Notify when pods are placed on nodes

### Communication Protocols

**gRPC Server (Port 50052):**
- Service: `ConsolidationEngine`
- Health checking: `grpc.health.v1.Health`
- Reflection: Optional (if `grpc_reflection` installed)

**Prometheus Exporter (Port 9000):**
- Endpoint: `/metrics`
- Format: Prometheus text format

---

## Data Flow

### Periodic Consolidation Flow

**Trigger:** Timer thread every `CONSOLIDATION_INTERVAL_SECONDS` (default: 300s)

**Step 1: Pre-Consolidation Checks**
1. Check if consolidation cooldown period has passed
2. Verify integration health (Sustainability Signals, PMS, Prometheus)
3. If in cooldown or integrations unhealthy, skip cycle

**Step 2: Data Collection**
1. Query Sustainability Signals:
   - `GetCarbonIntensity(location=DEFAULT_LOCATION)` → `carbon_intensity_gco2_kwh`
   - `GetThermalData(zone=DEFAULT_ZONE)` → `temperature_c`, `humidity_percent`
2. Update Prometheus gauges:
   - `greenscale_carbon_intensity_gco2_kwh` = carbon intensity
   - `greenscale_zone_temperature_c` = zone temperature
3. Query Prometheus for cluster metrics:
   - `cluster_cpu_utilization` (0-1 ratio)
   - `cluster_memory_utilization` (0-1 ratio)
4. Update Prometheus gauges:
   - `greenscale_cluster_cpu_utilization_ratio`
   - `greenscale_cluster_memory_utilization_ratio`

**Step 3: Consolidation Analysis**
1. Call `analyze_consolidation_opportunities()` (from `analysis.py`)
   - Get all nodes from Kubernetes API
   - Get all pods from Kubernetes API
   - Filter nodes:
     - Exclude nodes in placement cooldown
     - Exclude nodes in consolidation cooldown
     - Exclude control plane nodes
   - Calculate per-node utilization
   - Identify underutilized nodes (candidates for evacuation)
   - Select target nodes for consolidation
2. Apply zone-aware thermal adjustments (from `multi_zone_thermal.py`)
   - Query HVAC zones for all nodes
   - Adjust consolidation scores based on temperature
   - Penalize hot zones, prefer cool zones
3. Return consolidation plan:
   - `source_nodes`: Nodes to evacuate
   - `target_nodes`: Nodes to receive migrated pods
   - `expected_savings`: Estimated energy savings

**Step 4: Consolidation Execution**
For each source node:
1. **Cordon node:** `kubectl cordon <node>` (prevent new pods)
2. **Get all pods on node** from Kubernetes API
3. **Categorize pods:**
   - DaemonSets: Skip (system pods, will be recreated)
   - Standalone pods: Abort consolidation for this node (no controller to recreate)
   - Regular pods: Evict
4. **Migrate pods:** Call `migrate_pods(node, pods)` (from `k8s_integration.py`)
   - For each pod: `client.create_namespaced_pod_eviction(namespace, name, eviction_object)`
   - Wait for pods to terminate and recreate on other nodes
   - Timeout: 300 seconds per node
5. **Verify node is empty:** Check pod count = 0 (excluding DaemonSets)
6. **Power down node:** Call `power_down_node(node)` (from `power_integration.py`)
   - `POST http://pms:8080/nodes/{node_id}/power-off`
   - Wait for response
7. **Apply cooldown taint to target nodes:** `kubectl taint node <node> consolidation.greenscale.io/cooldown=true:NoSchedule`
8. **Uncordon target nodes:** `kubectl uncordon <node>`
9. **Calculate savings:** `calculate_energy_savings(node)` based on node power specs
10. **Update metrics:**
    - Increment `consolidation_engine_pods_migrated_total`
    - Increment `consolidation_engine_nodes_powered_down_total`
    - Add to `consolidation_engine_energy_saved_kwh`
    - Record `consolidation_engine_migration_duration_seconds`

**Step 5: Post-Consolidation**
1. Update `last_consolidation_time` to prevent immediate re-consolidation
2. Increment `consolidation_engine_consolidations_total` or `consolidation_engine_consolidations_failed_total`
3. Log consolidation summary

### Manual Consolidation Flow (via gRPC)

**Trigger:** `TriggerConsolidation(dry_run=false)` gRPC call

1. Validate request
2. Check cooldown (can be bypassed for manual triggers)
3. Execute consolidation analysis and execution (same as periodic flow)
4. Return `ConsolidationStatus` response with affected nodes

**Dry Run Mode:**
- Executes analysis only
- Does not migrate pods or power down nodes
- Returns consolidation plan in response

### Placement Notification Flow

**Trigger:** `NotifyPlacement(node_name, pod_name, namespace)` gRPC call from Decision Engine

1. Record placement: `recent_placements[node_name] = current_timestamp`
2. Apply placement cooldown period (default: 300s)
3. During this cooldown, node will be excluded from consolidation
4. Increment `greenscale_placement_notifications_total`
5. Return success status

---

## gRPC API Reference

### Service Definition

```protobuf
service ConsolidationEngine {
  rpc TriggerConsolidation(ConsolidationRequest) returns (ConsolidationStatus);
  rpc NotifyPlacement(PlacementNotification) returns (ConsolidationStatus);
  rpc GetConsolidationStatus(google.protobuf.Empty) returns (ConsolidationStatus);
}
```

### TriggerConsolidation

**Method:** `TriggerConsolidation`

**Request:**
```protobuf
message ConsolidationRequest {
  bool dry_run = 1;  // If true, analyze but don't execute
}
```

**Response:**
```protobuf
message ConsolidationStatus {
  bool success = 1;           // True if consolidation succeeded
  string message = 2;         // Human-readable status message
  repeated string affected_nodes = 3;  // Nodes involved in consolidation
}
```

**Example Call:**
```bash
grpcurl -plaintext -d '{"dry_run": false}' \
  localhost:50052 \
  consolidationengine.ConsolidationEngine/TriggerConsolidation
```

**Response Example:**
```json
{
  "success": true,
  "message": "Consolidation completed: 2 nodes powered down, 12 pods migrated, 1.5 kWh saved",
  "affected_nodes": ["k3s-agent1", "k3s-agent2"]
}
```

### NotifyPlacement

**Method:** `NotifyPlacement`

**Request:**
```protobuf
message PlacementNotification {
  string node_name = 1;   // Node where pod was placed
  string pod_name = 2;    // Pod name
  string namespace = 3;   // Pod namespace
}
```

**Response:** `ConsolidationStatus`

**Purpose:** Inform consolidation engine that Decision Engine placed a pod on a node, preventing immediate consolidation of that node.

**Example Call:**
```bash
grpcurl -plaintext -d '{"node_name": "k3s-agent1", "pod_name": "my-app-12345", "namespace": "default"}' \
  localhost:50052 \
  consolidationengine.ConsolidationEngine/NotifyPlacement
```

### GetConsolidationStatus

**Method:** `GetConsolidationStatus`

**Request:** Empty

**Response:** `ConsolidationStatus` (includes nodes in cooldown)

**Purpose:** Query current consolidation state and cooldown periods.

---

## Configuration

### Environment Variables

| Variable | Type | Default | Required | Description |
|----------|------|---------|----------|-------------|
| `PORT` | int | `50052` | No | gRPC server port |
| `CONSOLIDATION_INTERVAL_SECONDS` | int | `300` | No | Periodic consolidation interval (5 minutes) |
| `CONSOLIDATION_COOLDOWN_SECONDS` | int | `600` | No | Minimum time between consolidations (10 minutes) |
| `PLACEMENT_COOLDOWN_SECONDS` | int | `300` | No | Protection period for nodes with new placements (5 minutes) |
| `DECISION_ENGINE_INTEGRATION` | bool | `true` | No | Enable Decision Engine placement notifications |
| `DEFAULT_LOCATION` | string | `local` | No | Default location for carbon intensity queries |
| `DEFAULT_ZONE` | string | `z0` | No | Default HVAC zone for thermal queries |
| `METRICS_PORT` | int | `9000` | No | Prometheus metrics server port |
| `POWER_MANAGEMENT_SERVICE_URL` | string | Auto-detected | No | URL to Power Management Service |
| `SUSTAINABILITY_SIGNALS_ADDR` | string | Auto-detected | No | gRPC address for Sustainability Signals |
| `PROMETHEUS_BASE_URL` | string | Auto-detected | No | Prometheus query endpoint |

### Kubernetes RBAC

**ServiceAccount:** `greenscale-controller` (shared with other GreenScale services)

**Required ClusterRole Permissions:**
```yaml
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRole
metadata:
  name: greenscale-controller
rules:
  - apiGroups: [""]
    resources: ["nodes"]
    verbs: ["get", "list", "watch", "patch", "update"]
  - apiGroups: [""]
    resources: ["pods"]
    verbs: ["get", "list", "watch", "delete"]
  - apiGroups: [""]
    resources: ["pods/eviction"]
    verbs: ["create"]
  - apiGroups: ["policy"]
    resources: ["poddisruptionbudgets"]
    verbs: ["get", "list"]
```

---

## Prometheus Metrics

All metrics are exposed on port 9000 at `/metrics` endpoint.

### Consolidation Metrics

**`consolidation_engine_consolidations_total`** (Counter)
- **Labels:** `status` (success/failed)
- **Description:** Total number of consolidations by status
- **Use Case:** Track consolidation frequency and success rate

**`consolidation_engine_consolidations_failed_total`** (Counter)
- **Labels:** `reason` (failure reason)
- **Description:** Total number of failed consolidation attempts
- **Use Case:** Alert on failures

**`consolidation_engine_node_consolidations_total{source_node, status}`** (Counter)
- **Labels:** `source_node` (node name), `status` (success/failed)
- **Description:** Per-node consolidation event count
- **Use Case:** Identify frequently consolidated nodes

### Energy & Cost Metrics

**`consolidation_engine_energy_saved_kwh`** (Counter)
- **Description:** Cumulative energy saved through consolidation (kWh)
- **Use Case:** Track total energy savings over time

**`consolidation_engine_cost_saved_usd`** (Counter)
- **Description:** Cumulative cost savings through consolidation (USD)
- **Use Case:** Calculate ROI of GreenScale system

### Migration Metrics

**`consolidation_engine_pods_migrated_total`** (Counter)
- **Description:** Total number of pods successfully migrated
- **Use Case:** Track migration activity

**`consolidation_engine_pods_evicted_total`** (Counter)
- **Description:** Total number of pods evicted (includes failed migrations)
- **Use Case:** Compare with migrated to find failures

**`consolidation_engine_nodes_cordoned_total`** (Counter)
- **Description:** Total number of nodes cordoned for consolidation
- **Use Case:** Track node management actions

**`consolidation_engine_nodes_powered_down_total`** (Counter)
- **Description:** Total number of nodes powered down
- **Use Case:** Track infrastructure changes

### Performance Metrics

**`consolidation_engine_migration_duration_seconds`** (Histogram)
- **Description:** Time taken to migrate all pods from a node (seconds)
- **Buckets:** 10, 30, 60, 120, 300, 600
- **Use Case:** Monitor migration performance, detect slow migrations

**`consolidation_engine_rpc_latency_seconds{method}`** (Histogram)
- **Labels:** `method` (RPC method name)
- **Description:** gRPC call latency
- **Use Case:** Monitor API performance

### Environmental Metrics

**`consolidation_engine_last_carbon_g_per_kwh`** (Gauge)
- **Description:** Last observed carbon intensity of electricity grid (gCO2/kWh)
- **Use Case:** Visualize carbon-aware scheduling context

**`consolidation_engine_last_zone_temperature_c`** (Gauge)
- **Description:** Last observed HVAC zone temperature (Celsius)
- **Use Case:** Visualize thermal conditions affecting consolidation

### Cluster Metrics

**`consolidation_engine_cluster_cpu_utilization_ratio`** (Gauge)
- **Description:** Average cluster CPU utilization (0-1)
- **Use Case:** Monitor cluster load

**`consolidation_engine_cluster_memory_utilization_ratio`** (Gauge)
- **Description:** Average cluster memory utilization (0-1)
- **Use Case:** Monitor cluster load

### Health Metrics

**`consolidation_engine_integration_health{service}`** (Gauge)
- **Labels:** `service` (prometheus/signals/power-management)
- **Description:** Integration health status (0=unhealthy, 1=healthy)
- **Use Case:** Alert on integration failures

**`consolidation_engine_placement_notifications_total`** (Counter)
- **Description:** Total placement notifications received from Decision Engine
- **Use Case:** Verify Decision Engine integration is working

**`consolidation_engine_rpc_requests_total{method}`** (Counter)
- **Labels:** `method` (RPC method name)
- **Description:** Total RPC requests received
- **Use Case:** Track API usage

**`consolidation_engine_rpc_errors_total{method}`** (Counter)
- **Labels:** `method` (RPC method name)
- **Description:** Total RPC errors
- **Use Case:** Alert on API failures

---

## Operational Procedures

### Deployment

**Prerequisites:**
1. Kubernetes cluster with RBAC enabled
2. Power Management Service deployed
3. Sustainability Signals service deployed
4. Prometheus deployed (optional but recommended)
5. etcd deployed (for PMS)

**Steps:**
1. Deploy all GreenScale services (includes RBAC):
   ```bash
   kubectl apply -f deploy/k8s/k8s-greenscale.yaml
   ```

2. Build and push Docker image (if needed):
   ```bash
   docker build -t greenscale/consolidation-engine:dev pkg/consolidation_engine
   docker push <registry>/greenscale/consolidation-engine:dev
   ```

3. Deploy service:
   ```bash
   kubectl apply -f deploy/k8s/k8s-greenscale.yaml
   ```

4. Verify deployment:
   ```bash
   kubectl -n greenscale get pods -l app=consolidation-engine
   kubectl -n greenscale logs -l app=consolidation-engine
   ```

### Monitoring

**Health Checks:**
1. **Pod Running:** `kubectl -n greenscale get pods -l app=consolidation-engine`
2. **gRPC Health:** `grpcurl -plaintext localhost:50052 grpc.health.v1.Health/Check`
3. **Integration Health:** Check `consolidation_engine_integration_health` metric (should be 1.0)
4. **Periodic Consolidation:** Check logs for "=== Periodic Consolidation ===" messages every 300s

**Key Alerts:**
- `consolidation_engine_integration_health == 0` - Integration failure
- `rate(consolidation_engine_consolidations_failed_total[1h]) > 0` - Consolidation failures
- `rate(consolidation_engine_rpc_errors_total[5m]) > 0.1` - High RPC error rate

### Troubleshooting

**Problem: Periodic consolidation not running**
- Check if pod is running: `kubectl -n greenscale get pods -l app=consolidation-engine`
- Check logs for errors: `kubectl -n greenscale logs -l app=consolidation-engine --tail=100`
- Verify `CONSOLIDATION_INTERVAL_SECONDS` is set correctly
- Check if in cooldown period (look for "Consolidation still in cooldown" log)

**Problem: Pods not migrating**
- Check RBAC permissions: `kubectl auth can-i create pods/eviction --as=system:serviceaccount:greenscale:greenscale-consolidation`
- Check for PodDisruptionBudgets blocking eviction
- Look for standalone pods (pods without Deployment/ReplicaSet/StatefulSet)
- Increase log level to DEBUG for detailed migration logs

**Problem: Nodes not powering down**
- Check PMS connectivity: `curl http://power-management-service.greenscale.svc.cluster.local:8000/health`
- Verify node IDs match between Kubernetes and PMS: `kubectl get nodes -o name` vs `curl http://pms:8000/nodes`
- Check PMS logs: `kubectl -n greenscale logs -l app=power-management-service`
- Verify vmEngine is running (if using Multipass VMs)

**Problem: Integration health = 0**
- Check Sustainability Signals: `grpcurl -plaintext sustainability-signals.greenscale.svc.cluster.local:50053 grpc.health.v1.Health/Check`
- Check Prometheus: `curl http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090/-/healthy`
- Check PMS: `curl http://power-management-service.greenscale.svc.cluster.local:8000/health`

**Problem: Too frequent consolidations**
- Increase `CONSOLIDATION_COOLDOWN_SECONDS` (default 600s)
- Check for external triggers bypassing cooldown
- Review consolidation analysis logic in `analysis.py`

---

## Testing

### Manual Testing

**Trigger Manual Consolidation:**
```bash
# Port-forward gRPC service
kubectl -n greenscale port-forward svc/consolidation-engine 50052:50052

# Trigger consolidation (dry run)
grpcurl -plaintext -d '{"dry_run": true}' \
  localhost:50052 \
  consolidationengine.ConsolidationEngine/TriggerConsolidation

# Trigger consolidation (execute)
grpcurl -plaintext -d '{"dry_run": false}' \
  localhost:50052 \
  consolidationengine.ConsolidationEngine/TriggerConsolidation
```

**Send Placement Notification:**
```bash
grpcurl -plaintext -d '{"node_name": "k3s-agent1", "pod_name": "test-pod", "namespace": "default"}' \
  localhost:50052 \
  consolidationengine.ConsolidationEngine/NotifyPlacement
```

**Check Status:**
```bash
grpcurl -plaintext localhost:50052 \
  consolidationengine.ConsolidationEngine/GetConsolidationStatus
```

### Integration Testing

See `pkg/consolidation_engine/test/test_integration.py` for comprehensive integration tests.

**Run Integration Tests:**
```bash
cd pkg/consolidation_engine
python -m pytest test/test_integration.py -v
```

---

## Related Documentation

- **README:** `pkg/consolidation_engine/README.md`
- **Power Management Service:** `pkg/power_management_service/SERVICE_DOCUMENTATION.md`
- **Decision Engine:** `pkg/decision_engine/SERVICE_DOCUMENTATION.md`
- **Sustainability Signals:** `pkg/sustainability_signals/SERVICE_DOCUMENTATION.md`
- **Analysis Logic:** See `analysis.py` for consolidation algorithm details
- **Thermal Optimization:** See `multi_zone_thermal.py` for zone-aware logic
