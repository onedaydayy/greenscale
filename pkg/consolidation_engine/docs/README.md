# Consolidation Engine

The Consolidation Engine is a core component of the GreenScale platform that performs energy-aware workload consolidation by analyzing cluster utilization, migrating pods from underutilized nodes, and powering down idle nodes to reduce energy consumption.

## Purpose

The Consolidation Engine continuously monitors cluster resource utilization and executes intelligent consolidation decisions to:
- **Reduce energy consumption** by consolidating workloads onto fewer nodes
- **Lower operational costs** by powering down idle infrastructure
- **Consider environmental factors** like carbon intensity and thermal conditions
- **Track savings** in terms of energy (kWh) and cost (USD)
- **Coordinate with other services** to prevent scheduling conflicts

## Architecture

```
┌──────────────────────────────────────────────────────────────┐
│                    Consolidation Engine                      │
│                     (gRPC Service)                            │
└─────────────┬───────────────────────────┬────────────────────┘
              │                           │
              ▼                           ▼
    ┌──────────────────┐        ┌─────────────────────┐
    │  Periodic Timer  │        │  gRPC API Endpoints │
    │   (300s loop)    │        │  - TriggerConsol... │
    └────────┬─────────┘        │  - NotifyPlacement  │
             │                  │  - GetStatus        │
             │                  └─────────────────────┘
             ▼
    ┌──────────────────────────────────────────────┐
    │         Consolidation Analysis               │
    │  1. Query sustainability signals             │
    │  2. Get cluster metrics from Prometheus      │
    │  3. Analyze node utilization                 │
    │  4. Select nodes for consolidation           │
    └──────────────┬───────────────────────────────┘
                   │
                   ▼
    ┌──────────────────────────────────────────────┐
    │         Consolidation Execution              │
    │  1. Migrate pods to target nodes             │
    │  2. Power down evacuated nodes               │
    │  3. Apply cooldown taints                    │
    │  4. Calculate energy savings                 │
    └──────────────┬───────────────────────────────┘
                   │
                   ▼
    ┌──────────────────────────────────────────────┐
    │  Integration Layer                           │
    │  - Kubernetes API (pod migration)            │
    │  - Power Management Service (node power)     │
    │  - Sustainability Signals (carbon/thermal)   │
    │  - Prometheus (metrics)                      │
    └──────────────────────────────────────────────┘
```

## Key Features

### Automated Consolidation
- **Periodic Execution:** Runs every 300 seconds (configurable)
- **Utilization Analysis:** Monitors CPU and memory across all nodes
- **Smart Selection:** Identifies underutilized nodes for evacuation
- **Cooldown Protection:** Prevents consolidation churn with configurable cooldown periods

### Zone-Aware Thermal Optimization
- **HVAC Integration:** Considers datacenter thermal conditions
- **Hot Zone Evacuation:** Prioritizes migrating workloads from hot zones
- **Cool Zone Preference:** Targets consolidation to cooler zones
- **Thermal Penalties:** Adjusts consolidation scores based on zone temperature

### Energy & Cost Tracking
- **Real-time Metrics:** Tracks energy saved (kWh) and cost reduction (USD)
- **Historical Data:** Maintains consolidation history for analysis
- **Per-Node Tracking:** Records consolidation events for each node
- **Prometheus Integration:** Exposes all metrics for monitoring

### Conflict Prevention
- **Placement Notifications:** Receives notifications from Decision Engine when pods are placed
- **Placement Cooldown:** Protects recently-used nodes from immediate consolidation
- **Consolidation Cooldown:** Prevents too-frequent consolidation attempts

## Service Dependencies

**Outbound:**
- **Kubernetes API:** Pod migration, node cordoning/uncordoning
- **Power Management Service (REST):** Node power control (`POST /nodes/{node_id}/power-off`)
- **Sustainability Signals (gRPC):** Carbon intensity and thermal data (`GetCarbonIntensity`, `GetThermalData`)
- **Prometheus (HTTP):** Cluster metrics queries
- **Decision Engine (Notification):** Receives placement notifications

**Inbound:**
- **Control Panel (gRPC):** Manual consolidation triggers
- **Decision Engine (gRPC):** Placement notifications

## gRPC API

**Service:** `ConsolidationEngine` (Port 50052)

### TriggerConsolidation
Manually trigger a consolidation analysis and execution.

**Request:**
```protobuf
message ConsolidationRequest {
  bool dry_run = 1;  // If true, analyze but don't execute
}
```

**Response:**
```protobuf
message ConsolidationStatus {
  bool success = 1;
  string message = 2;
  repeated string affected_nodes = 3;
}
```

### NotifyPlacement
Notify consolidation engine that Decision Engine placed a pod on a node (prevents immediate consolidation).

**Request:**
```protobuf
message PlacementNotification {
  string node_name = 1;
  string pod_name = 2;
  string namespace = 3;
}
```

**Response:** `ConsolidationStatus`

### GetConsolidationStatus
Get current consolidation status and nodes in cooldown.

**Request:** Empty

**Response:** `ConsolidationStatus`

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `PORT` | `50052` | gRPC server port |
| `CONSOLIDATION_INTERVAL_SECONDS` | `300` | How often to run periodic consolidation |
| `CONSOLIDATION_COOLDOWN_SECONDS` | `600` | Minimum time between consolidations |
| `PLACEMENT_COOLDOWN_SECONDS` | `300` | Protection period for newly-placed nodes |
| `DECISION_ENGINE_INTEGRATION` | `true` | Enable Decision Engine integration |
| `DEFAULT_LOCATION` | `local` | Default location for carbon queries |
| `DEFAULT_ZONE` | `z0` | Default HVAC zone |
| `METRICS_PORT` | `9000` | Prometheus metrics port |

## Deployment

### Kubernetes
```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: consolidation-engine
  namespace: greenscale
spec:
  replicas: 1
  template:
    spec:
      serviceAccountName: greenscale-controller
      containers:
        - name: consolidation-engine
          image: greenscale/consolidation-engine:dev
          ports:
            - containerPort: 50052
              name: grpc
            - containerPort: 9000
              name: metrics
          env:
            - name: PORT
              value: "50052"
            - name: CONSOLIDATION_INTERVAL_SECONDS
              value: "300"
            - name: METRICS_PORT
              value: "9000"
```

### ServiceAccount (RBAC)
The Consolidation Engine requires permissions to:
- List/get nodes and pods
- Cordon/uncordon nodes
- Evict pods
- Apply taints to nodes

See `deploy/k8s/k8s-greenscale.yaml` for full RBAC configuration (uses `greenscale-controller` ServiceAccount).

## Monitoring

### Key Metrics

**Consolidation Activity:**
- `consolidation_engine_consolidations_total` - Successfully completed consolidations
- `consolidation_engine_consolidations_failed_total` - Failed consolidation attempts
- `consolidation_engine_node_consolidations_total{source_node}` - Per-node consolidation count

**Energy & Cost Savings:**
- `consolidation_engine_energy_saved_kwh` - Cumulative energy saved
- `consolidation_engine_cost_saved_usd` - Cumulative cost reduction

**Migration Activity:**
- `consolidation_engine_pods_migrated_total` - Pods successfully migrated
- `consolidation_engine_pods_evicted_total` - Pods evicted
- `consolidation_engine_nodes_powered_down_total` - Nodes powered down

**Performance:**
- `consolidation_engine_migration_duration_seconds` - Time to migrate pods (histogram)
- `consolidation_engine_rpc_latency_seconds` - RPC call latency

**Health:**
- `consolidation_engine_integration_health` - Integration health status (0=unhealthy, 1=healthy)

### Example PromQL Queries

**Total energy saved in last 24 hours:**
```promql
increase(consolidation_engine_energy_saved_kwh[24h])
```

**Consolidation success rate:**
```promql
rate(consolidation_engine_consolidations_total{status="success"}[1h]) /
rate(consolidation_engine_consolidations_total[1h])
```

**Nodes powered down per hour:**
```promql
rate(consolidation_engine_nodes_powered_down_total[1h]) * 3600
```

## Consolidation Workflow

**Step 1: Analysis**
1. Query Sustainability Signals for carbon intensity and thermal data
2. Query Prometheus for cluster CPU/memory utilization
3. Get node metrics from Kubernetes
4. Identify underutilized nodes (candidates for evacuation)
5. Apply zone-aware thermal adjustments

**Step 2: Selection**
- Filter out nodes in cooldown (recent placements or consolidations)
- Skip nodes with standalone pods (pods without controllers)
- Skip nodes that are already being evacuated

**Step 3: Execution**
1. Cordon source node (prevent new pods)
2. Migrate all pods to target nodes
   - Handle DaemonSets (skip, don't block consolidation)
   - Use Kubernetes eviction API for graceful termination
3. Verify node is empty
4. Power down node via Power Management Service
5. Apply cooldown taint to target nodes
6. Uncordon target nodes

**Step 4: Tracking**
- Calculate energy savings based on node power consumption
- Update Prometheus metrics
- Record consolidation in history

## Operational Commands

### Trigger Manual Consolidation
```bash
# Using grpcurl (requires grpc_reflection)
grpcurl -plaintext localhost:50052 \
  consolidationengine.ConsolidationEngine/TriggerConsolidation

# Dry run (analyze only, don't execute)
grpcurl -plaintext -d '{"dry_run": true}' localhost:50052 \
  consolidationengine.ConsolidationEngine/TriggerConsolidation
```

### Check Status
```bash
kubectl -n greenscale logs -l app=consolidation-engine --tail=50
```

### View Metrics
```bash
kubectl -n greenscale port-forward svc/consolidation-engine 9000:9000
curl http://localhost:9000/metrics | grep consolidation_engine
```

## Troubleshooting

**Problem: Consolidation not running**
- Check periodic timer logs
- Verify `CONSOLIDATION_INTERVAL_SECONDS` is set correctly
- Check if service is in cooldown period

**Problem: Pods not migrating**
- Verify Kubernetes RBAC permissions
- Check for PodDisruptionBudgets blocking eviction
- Look for standalone pods (pods without Deployment/ReplicaSet)

**Problem: Nodes not powering down**
- Check Power Management Service connectivity
- Verify node IDs match between K8s and PMS
- Review PMS logs for errors

**Problem: Integration health = 0**
- Check Sustainability Signals connectivity (port 50053)
- Verify Prometheus endpoint is accessible
- Test Power Management Service health endpoint

## Related Documentation

- **Service Documentation:** `SERVICE_DOCUMENTATION.md` (detailed technical reference)
- **Power Management Service:** `../power_management_service/README.md`
- **Decision Engine:** `../decision_engine/README.md`
- **Sustainability Signals:** `../sustainability_signals/README.md`
