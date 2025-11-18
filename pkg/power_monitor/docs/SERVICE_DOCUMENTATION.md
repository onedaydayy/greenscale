# Power Monitor - Technical Documentation

## Service Overview

**Service Name**: Power Monitor
**Type**: Metrics Exporter (Prometheus-based)
**Language**: Python 3.11+
**Metrics Port**: 9003 (Prometheus)
**Namespace**: `greenscale`

### Purpose

The Power Monitor is a **real-time power consumption tracking service** that calculates dynamic power usage for Kubernetes nodes based on actual CPU/memory utilization from Prometheus and hardware specifications from etcd. It provides accurate power metrics for energy-aware scheduling decisions.

### Core Responsibilities

1. **Power Calculation**: Calculate real-time power consumption using linear power model
2. **Metrics Collection**: Query Prometheus for CPU/memory utilization from node_exporter
3. **Metadata Management**: Fetch node hardware specs (TDP, idle/max power) from etcd
4. **Energy Tracking**: Calculate cumulative energy consumption (kWh) over time
5. **Carbon Accounting**: Compute carbon emissions based on grid carbon intensity
6. **Metrics Export**: Expose comprehensive Prometheus metrics on port 9003

**Key Principle**: **NO FAKE DATA** - All calculations based on real metrics and hardware specifications

---

## System Architecture

### Service Position in GreenScale

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         GreenScale Platform                             │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ┌──────────────────┐        ┌──────────────────┐                     │
│  │  Node Exporter   │ ────▶  │  Prometheus      │                     │
│  │  (system pods)   │        │  Port: 9090      │                     │
│  │  Port: 9100      │        └─────────┬────────┘                     │
│  └──────────────────┘                  │                               │
│                                        │ PromQL queries                │
│                                        ▼                               │
│                              ┌──────────────────┐                      │
│                              │ Power Monitor    │                      │
│                              │  (this service)  │                      │
│                              │  Port: 9003      │                      │
│                              └─────────┬────────┘                      │
│                                        │                               │
│                    ┌───────────────────┴───────────────────┐           │
│                    │ Queries:                               │           │
│                    │ - etcd (node metadata)                 │           │
│                    │ - sustainability_signals (carbon data) │           │
│                    └───────────────────────────────────┬────┘           │
│                                                        │                │
│                                                        │ Metrics export │
│                                                        ▼                │
│                              ┌──────────────────────────┐              │
│                              │   Prometheus             │              │
│                              │   (scrapes :9003)        │              │
│                              └──────────────────────────┘              │
│                                       ▲                                 │
│                              ┌────────┴────────┐                       │
│                              │                 │                       │
│                    ┌─────────┴──────┐  ┌──────┴──────────┐            │
│                    │ Decision Engine│  │  Consolidation  │            │
│                    │  (uses metrics)│  │  Engine         │            │
│                    └────────────────┘  └─────────────────┘            │
└─────────────────────────────────────────────────────────────────────────┘
```

### Communication Patterns

| Direction | Protocol | Endpoint | Purpose |
|-----------|----------|----------|---------|
| **Outbound** | HTTP | `prometheus.monitoring.svc:9090` | Query node_exporter metrics (CPU/memory) |
| **Outbound** | etcd v3 | `etcd.datastore.svc:2379` | Read node hardware metadata |
| **Outbound** | gRPC | `sustainability-signals.greenscale.svc:50053` | Fetch carbon intensity |
| **Inbound** | HTTP | `:9003/metrics` | Prometheus metrics scrape |

---

## Data Flow

### Complete Monitoring Flow (Every 30 Seconds)

```
┌─────────────────────────────────────────────────────────────────────────┐
│ 1. Fetch Registered Nodes (etcd_client.py:get_all_nodes_metadata)       │
│    - Query etcd: GET /greenscale/nodes/{node_id}/metadata               │
│    - For each node, extract:                                            │
│      * hardware.cpu_cores: int                                          │
│      * hardware.memory_gb: int                                          │
│      * hardware.power_draw_idle_watts: int (e.g., 45W)                  │
│      * hardware.power_draw_max_watts: int (e.g., 95W)                   │
│      * zone: string (e.g., "zone-a")                                    │
│      * hvac_zone: string (e.g., "hvac-zone-1")                          │
│      * location: string (e.g., "US")                                    │
│    - Returns: Dict[node_id, metadata]                                   │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ nodes_metadata (dict of node metadata)
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 2. Query Node Utilization (prometheus_query.py:get_node_metrics)        │
│    For each node_id:                                                    │
│      a) CPU Utilization Query:                                          │
│         promql = '1 - avg(rate(node_cpu_seconds_total{mode="idle",     │
│                   instance=~"<node_id>.*"}[5m]))'                       │
│         Response: CPU utilization ratio (0-1, e.g., 0.65 = 65%)         │
│                                                                          │
│      b) Memory Utilization Query:                                       │
│         promql = '1 - (node_memory_MemAvailable_bytes{instance=~       │
│                   "<node_id>.*"} / node_memory_MemTotal_bytes{         │
│                   instance=~"<node_id>.*"})'                            │
│         Response: Memory utilization ratio (0-1, e.g., 0.42 = 42%)      │
│                                                                          │
│    - Returns: {"cpu": 0.65, "memory": 0.42} or {None, None} if missing  │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ metrics (cpu_util, mem_util)
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 3. Calculate Power Consumption (power_calculator.py)                    │
│    Input:                                                               │
│      - cpu_utilization: 0.65 (from Prometheus)                          │
│      - memory_utilization: 0.42 (from Prometheus, not used in calc)     │
│      - power_idle_watts: 45 (from etcd)                                 │
│      - power_max_watts: 95 (from etcd)                                  │
│      - memory_gb: 8 (from etcd)                                         │
│                                                                          │
│    Linear Power Model:                                                  │
│      # CPU power (scales with utilization)                              │
│      power_cpu_dynamic_range = power_max - power_idle  # 95 - 45 = 50W  │
│      power_cpu = power_idle + (dynamic_range × cpu_util)                │
│                = 45 + (50 × 0.65) = 45 + 32.5 = 77.5W                   │
│                                                                          │
│      # Memory power (static, ~4W per 8GB DIMM)                          │
│      power_memory = (memory_gb / 8.0) × 4.0                             │
│                   = (8 / 8.0) × 4.0 = 4.0W                              │
│                                                                          │
│      # Total power                                                      │
│      power_total = power_cpu + power_memory                             │
│                  = 77.5 + 4.0 = 81.5W                                   │
│                                                                          │
│    Returns: {                                                           │
│      "power_cpu_watts": 77.5,                                           │
│      "power_memory_watts": 4.0,                                         │
│      "power_total_watts": 81.5                                          │
│    }                                                                    │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ power_breakdown
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 4. Calculate Energy Consumption (power_calculator.py)                   │
│    E (kWh) = P (watts) / 1000 × t (seconds) / 3600                      │
│                                                                          │
│    For UPDATE_INTERVAL = 30 seconds:                                    │
│      energy_kwh = 81.5 / 1000 × 30 / 3600                               │
│                 = 0.0815 × 0.00833                                      │
│                 = 0.000679 kWh (increment per update)                   │
│                                                                          │
│    Cumulative energy (counter metric):                                  │
│      node_energy_consumption_kwh_total += 0.000679                      │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ energy_kwh (incremental)
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 5. Calculate Carbon Emissions (sustainability_client.py + calculator)   │
│    a) Fetch carbon intensity:                                           │
│       - gRPC: sustainability_signals.GetCarbonIntensity(location="US")  │
│       - Response: grams_co2_per_kwh (e.g., 385.2 gCO2/kWh)              │
│       - Fallback: DEFAULT_CARBON_INTENSITY = 300.0 if service unavail   │
│                                                                          │
│    b) Calculate emissions:                                              │
│       carbon_gco2 = energy_kwh × carbon_intensity                       │
│                   = 0.000679 × 385.2                                    │
│                   = 0.262 gCO2 (increment per update)                   │
│                                                                          │
│    Cumulative emissions (counter metric):                               │
│      node_carbon_emissions_gco2_total += 0.262                          │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ carbon_gco2 (incremental)
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 6. Update Prometheus Metrics (server.py)                                │
│    Gauge metrics (instant values):                                      │
│      - greenscale_node_power_consumption_watts{node_id, zone,           │
│          hvac_zone} = 81.5                                              │
│      - greenscale_node_cpu_power_watts{node_id} = 77.5                  │
│      - greenscale_node_memory_power_watts{node_id} = 4.0                │
│      - greenscale_node_cpu_utilization_ratio{node_id} = 0.65            │
│      - greenscale_node_memory_utilization_ratio{node_id} = 0.42         │
│                                                                          │
│    Counter metrics (cumulative):                                        │
│      - greenscale_node_energy_consumption_kwh_total{node_id}.inc(0.000679)│
│      - greenscale_node_carbon_emissions_gco2_total{node_id,             │
│          location}.inc(0.262)                                           │
│                                                                          │
│    Cluster-wide aggregates:                                             │
│      - greenscale_cluster_power_total_watts{cluster} = sum(node_power)  │
│      - greenscale_cluster_energy_consumption_kwh_total{cluster}.inc()   │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ Metrics exposed on :9003/metrics
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 7. Prometheus Scrape (every 15s by default)                             │
│    GET http://power-monitor.greenscale.svc:9003/metrics                 │
│    Stores metrics in time-series database for queries                   │
└─────────────────────────────────────────────────────────────────────────┘
```

### Timing Characteristics

- **Update Interval**: 30 seconds (configurable via `UPDATE_INTERVAL_SECONDS`)
- **Prometheus Scrape**: 15 seconds (default Prometheus config)
- **etcd Query Latency**: ~10-20ms per node
- **Prometheus Query Latency**: ~50-100ms per query
- **Total Cycle Time**: ~100-200ms for 3 nodes

---

## Configuration

### Environment Variables

| Variable | Type | Default | Required | Description |
|----------|------|---------|----------|-------------|
| `PROMETHEUS_BASE_URL` | string | `http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090` | Yes | Prometheus API endpoint |
| `ETCD_ENDPOINTS` | string | `etcd.datastore.svc.cluster.local:2379` | Yes | etcd server address |
| `SUSTAINABILITY_SIGNALS_ADDR` | string | `sustainability-signals.greenscale.svc.cluster.local:50053` | No | Sustainability signals gRPC address |
| `METRICS_PORT` | int | `9003` | No | Prometheus metrics HTTP port |
| `UPDATE_INTERVAL_SECONDS` | int | `30` | No | How often to update metrics |
| `DEFAULT_CARBON_INTENSITY` | float | `300.0` | No | Fallback carbon intensity (gCO2/kWh) if sustainability_signals unavailable |

### Node Metadata Requirements

Each node must be registered in etcd with hardware specifications:

**etcd Key**: `/greenscale/nodes/{node_id}/metadata`

**Required Fields**:
```json
{
  "hardware": {
    "cpu_cores": 4,
    "memory_gb": 8,
    "power_draw_idle_watts": 45,
    "power_draw_max_watts": 95
  },
  "zone": "zone-a",
  "hvac_zone": "hvac-zone-1",
  "location": "US"
}
```

**Power Specifications**:
- `power_draw_idle_watts`: Idle power (~40-50% of TDP for servers)
- `power_draw_max_watts`: Maximum power (~90-100% of TDP)

---

## Power Calculation Model

### Linear Power Model

The service uses a **linear power model** (industry-standard for server CPUs):

```
P_total = P_idle + (P_max - P_idle) × CPU_utilization + P_memory
```

Where:
- **P_idle**: Idle power consumption from node metadata (~40-50% of TDP)
- **P_max**: Maximum power consumption from node metadata (~90-100% of TDP)
- **CPU_utilization**: Real-time CPU usage from Prometheus (0.0 to 1.0)
- **P_memory**: Static memory power (~4W per 8GB DIMM)

### Example Calculation

**Node Specifications**:
- Idle power: 45W
- Max power: 95W
- Memory: 8GB

**Current State**:
- CPU utilization: 60% (0.60)
- Memory utilization: 40% (not used in calculation)

**Calculation**:
1. **CPU Power**:
   - Dynamic range = 95W - 45W = 50W
   - CPU power = 45W + (50W × 0.60) = 45W + 30W = **75W**

2. **Memory Power**:
   - Memory power = (8GB / 8GB) × 4W = **4W**

3. **Total Power**:
   - Total = 75W + 4W = **79W**

### Industry Validation

**Linear model accuracy**:
- **20-80% utilization**: ±5% error (acceptable for server workloads)
- **< 20% utilization**: Slight underestimation (idle power dominates)
- **> 80% utilization**: Slight overestimation (CPU power curve flattens)

**References**:
- SPEC Power benchmarks
- Google datacenter efficiency studies
- Intel/AMD power management documentation

---

## Prometheus Metrics

### Exposed Metrics

Available at `:9003/metrics`:

#### Real-Time Power Metrics (Gauges)

```prometheus
# Total node power consumption (watts)
greenscale_node_power_consumption_watts{node_id="k3s-master",zone="zone-a",hvac_zone="hvac-zone-1"} 81.5

# CPU power component (watts)
greenscale_node_cpu_power_watts{node_id="k3s-master"} 77.5

# Memory power component (watts)
greenscale_node_memory_power_watts{node_id="k3s-master"} 4.0

# Cluster total power (watts)
greenscale_cluster_power_total_watts{cluster="k3s"} 227.5
```

#### Utilization Metrics (Gauges)

```prometheus
# CPU utilization ratio (0-1)
greenscale_node_cpu_utilization_ratio{node_id="k3s-master"} 0.65

# Memory utilization ratio (0-1)
greenscale_node_memory_utilization_ratio{node_id="k3s-master"} 0.42
```

#### Cumulative Energy & Carbon (Counters)

```prometheus
# Cumulative energy consumption (kWh)
greenscale_node_energy_consumption_kwh_total{node_id="k3s-master"} 2.45

# Cumulative carbon emissions (gCO2)
greenscale_node_carbon_emissions_gco2_total{node_id="k3s-master",location="US"} 943.5

# Cluster cumulative energy (kWh)
greenscale_cluster_energy_consumption_kwh_total{cluster="k3s"} 7.32
```

#### Service Health Metrics

```prometheus
# Number of nodes monitored
greenscale_power_monitor_nodes_monitored 3

# Error counts by type
greenscale_power_monitor_errors_total{error_type="missing_metrics"} 0
greenscale_power_monitor_errors_total{error_type="prometheus_query_failed"} 0
greenscale_power_monitor_errors_total{error_type="etcd_fetch_failed"} 0
```

### Useful PromQL Queries

**Current cluster power consumption**:
```promql
sum(greenscale_node_power_consumption_watts)
```

**Average power per node**:
```promql
avg(greenscale_node_power_consumption_watts)
```

**Energy consumption rate (kW)**:
```promql
rate(greenscale_node_energy_consumption_kwh_total[5m]) * 3600
```

**Power efficiency (watts per CPU core)**:
```promql
greenscale_node_power_consumption_watts / on(node_id) group_left greenscale_node_cpu_utilization_ratio
```

**Carbon emissions rate (gCO2/hour)**:
```promql
rate(greenscale_node_carbon_emissions_gco2_total[1h]) * 3600
```

---

## Deployment

### Kubernetes Deployment

Defined in `deploy/k8s/k8s-greenscale.yaml`:

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: power-monitor
  namespace: greenscale
spec:
  replicas: 1
  selector:
    matchLabels:
      app: power-monitor
  template:
    metadata:
      labels:
        app: power-monitor
    spec:
      containers:
      - name: power-monitor
        image: greenscale/power-monitor:dev
        imagePullPolicy: Never
        env:
        - name: PROMETHEUS_BASE_URL
          value: "http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090"
        - name: ETCD_ENDPOINTS
          value: "etcd.datastore.svc.cluster.local:2379"
        - name: SUSTAINABILITY_SIGNALS_ADDR
          value: "sustainability-signals.greenscale.svc.cluster.local:50053"
        - name: METRICS_PORT
          value: "9003"
        - name: UPDATE_INTERVAL_SECONDS
          value: "30"
        - name: DEFAULT_CARBON_INTENSITY
          value: "300.0"
        ports:
        - containerPort: 9003
          name: metrics
        resources:
          requests:
            memory: "64Mi"
            cpu: "50m"
          limits:
            memory: "128Mi"
            cpu: "200m"
---
apiVersion: v1
kind: Service
metadata:
  name: power-monitor
  namespace: greenscale
spec:
  selector:
    app: power-monitor
  ports:
  - name: metrics
    port: 9003
    targetPort: 9003
```

### Resource Requirements

**Measured Resource Usage**:
- **CPU**: ~20-50 mCPU (very lightweight)
- **Memory**: ~40-60 MB RSS
- **Network**: ~2 KB per update cycle (Prometheus queries)

---

## Troubleshooting

### No Metrics Showing

**Error**: `greenscale_node_power_consumption_watts` not appearing in Prometheus

**Diagnosis**:
```bash
# Check pod status
kubectl -n greenscale get pods -l app=power-monitor

# Check logs
kubectl -n greenscale logs -l app=power-monitor

# Port-forward and test metrics endpoint
kubectl -n greenscale port-forward svc/power-monitor 9003:9003
curl http://localhost:9003/metrics | grep greenscale_node_power
```

**Common Causes**:
1. **No nodes registered**: Check `etcdctl get --prefix /greenscale/nodes/`
2. **node_exporter not running**: Check `kubectl -n monitoring get pods | grep node-exporter`
3. **Prometheus unreachable**: Verify `PROMETHEUS_BASE_URL` is correct

---

### Power Values Seem Incorrect

**Diagnosis**:
```bash
# Check node metadata
curl http://pms:8080/nodes | jq '.[] | {node_id, hardware}'

# Verify utilization metrics
curl 'http://prometheus:9090/api/v1/query?query=node_cpu_seconds_total'

# Check calculation logs (set DEBUG level)
kubectl -n greenscale logs -l app=power-monitor | grep "Power calculation"
```

**Expected Values**:
- Idle power: 40-50% of TDP (e.g., 45W for 100W TDP)
- Max power: 90-100% of TDP (e.g., 95W for 100W TDP)
- Memory power: 0.5-1W per GB (~4W for 8GB)

---

## Related Documentation

- **Main README**: `pkg/power_monitor/README.md`
- **Decision Engine**: `pkg/decision_engine/README.md`
- **Consolidation Engine**: `pkg/consolidation_engine/README.md`
- **Power Management Service**: `pkg/power_management_service/README.md`
