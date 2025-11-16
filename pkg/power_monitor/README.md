# GreenScale Power Monitor Service

**Real-time power consumption monitoring based on actual node metrics**

## Overview

The Power Monitor service calculates dynamic power consumption for Kubernetes nodes by combining:
1. **Hardware metadata from etcd** (CPU model, TDP, idle/max power specifications)
2. **Real utilization metrics from Prometheus** (CPU and memory usage from node_exporter)

**NO FAKE DATA** - All calculations based on real metrics and hardware specifications.

## Architecture

```
┌─────────────────────────────────────────────────┐
│      GreenScale Power Monitor Service            │
├─────────────────────────────────────────────────┤
│                                                   │
│  1. Prometheus Client (prometheus_query.py)     │
│     ↓ Query node_cpu_seconds_total              │
│     ↓ Query node_memory_MemAvailable_bytes      │
│                                                   │
│  2. etcd Client (etcd_client.py)                │
│     ↓ Fetch node metadata (TDP, idle/max power) │
│                                                   │
│  3. Power Calculator (power_calculator.py)       │
│     ↓ P = P_idle + (P_max - P_idle) * CPU_util │
│                                                   │
│  4. Prometheus Exporter (server.py)             │
│     ↓ Expose greenscale_node_power_consumption_watts
│                                                   │
└─────────────────────────────────────────────────┘
```

## Files

- **server.py** - Main service with monitoring loop and Prometheus metrics exporter
- **prometheus_query.py** - Client to query node_exporter metrics from Prometheus
- **etcd_client.py** - Client to fetch node hardware metadata from etcd
- **power_calculator.py** - Power calculation engine using linear model
- **requirements.txt** - Python dependencies
- **Dockerfile** - Container image definition

## Power Calculation Model

Uses a **linear power model** (sufficient for academic demonstration):

```python
P_total = P_idle + (P_max - P_idle) * CPU_utilization + P_memory

Where:
- P_idle: Idle power consumption from node metadata (~40-50% of TDP)
- P_max: Maximum power consumption from node metadata (~90-100% of TDP)
- CPU_utilization: Real-time CPU usage from Prometheus node_exporter (0.0 to 1.0)
- P_memory: Static memory power (~4W per 8GB DIMM)
```

**Example**:
```
Node: k3s-master
Metadata: P_idle=45W, P_max=95W, Memory=2GB
Current: CPU=60%, Memory=40%

Calculation:
P_cpu = 45 + (95 - 45) * 0.60 = 45 + 30 = 75W
P_memory = (2/8) * 4 = 1W
P_total = 75 + 1 = 76W
```

## Metrics Exposed

All metrics exposed on port **9003** at `/metrics`:

### Real-time Power Metrics
- `greenscale_node_power_consumption_watts{node_id, zone, hvac_zone}` - Total power consumption
- `greenscale_node_cpu_power_watts{node_id}` - CPU power component
- `greenscale_node_memory_power_watts{node_id}` - Memory power component (static)
- `greenscale_cluster_power_total_watts{cluster}` - Cluster-wide total power

### Utilization Metrics (from node_exporter)
- `greenscale_node_cpu_utilization_ratio{node_id}` - CPU utilization (0-1)
- `greenscale_node_memory_utilization_ratio{node_id}` - Memory utilization (0-1)

### Cumulative Energy & Carbon
- `greenscale_node_energy_consumption_kwh_total{node_id}` - Energy consumed since service start
- `greenscale_node_carbon_emissions_gco2_total{node_id, location}` - Carbon emissions
- `greenscale_cluster_energy_consumption_kwh_total{cluster}` - Cluster energy total

### Service Health
- `greenscale_power_monitor_errors_total{error_type}` - Error counter
- `greenscale_power_monitor_nodes_monitored` - Number of nodes currently monitored

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `PROMETHEUS_BASE_URL` | `http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090` | Prometheus API endpoint |
| `ETCD_ENDPOINTS` | `etcd.datastore.svc.cluster.local:2379` | etcd connection string |
| `METRICS_PORT` | `9003` | Port to expose Prometheus metrics |
| `UPDATE_INTERVAL_SECONDS` | `30` | How often to update metrics (seconds) |
| `DEFAULT_CARBON_INTENSITY` | `300.0` | Default carbon intensity in gCO2/kWh (US grid average) |

## Dependencies

```
requests==2.31.0
prometheus-client==0.19.0
git+https://github.com/kragniz/python-etcd3.git@e58a899579ba416449c4e225b61f039457c8072a
```

## Deployment

### Docker Compose (Local Testing)
```bash
docker compose up power_monitor
```

### Kubernetes
```bash
kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/k8s-greenscale.yaml
```

The service will automatically:
1. Connect to Prometheus and etcd
2. Discover all registered nodes from etcd
3. Query node_exporter metrics every 30 seconds
4. Calculate power consumption dynamically
5. Expose metrics for Prometheus scraping

## Verification

Check if service is running:
```bash
kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n greenscale | grep power-monitor
```

Port-forward to access metrics:
```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale port-forward svc/power-monitor 9003:9003
```

View metrics:
```bash
curl http://localhost:9003/metrics | grep greenscale_node_power
```

Expected output:
```
greenscale_node_power_consumption_watts{node_id="k3s-master",zone="zone-a",hvac_zone="hvac-zone-1"} 76.5
greenscale_node_power_consumption_watts{node_id="k3s-agent1",zone="zone-b",hvac_zone="hvac-zone-2"} 42.3
greenscale_node_power_consumption_watts{node_id="k3s-agent2",zone="zone-c",hvac_zone="hvac-zone-3"} 108.7
greenscale_cluster_power_total_watts{cluster="k3s"} 227.5
```

## Prometheus Queries

View power consumption in Prometheus:
```promql
greenscale_node_power_consumption_watts
```

Calculate energy consumption rate:
```promql
rate(greenscale_node_energy_consumption_kwh_total[5m])
```

Compare nodes by power efficiency:
```promql
greenscale_node_power_consumption_watts / greenscale_node_cpu_utilization_ratio
```

## Integration with GreenScale

The power monitor service is designed to work with:
- **decision_engine** - Uses power metrics for energy-aware pod placement
- **consolidation_engine** - Uses power metrics to identify consolidation opportunities
- **sustainability_signals** - Provides carbon intensity for emissions calculations
- **Grafana dashboards** - Visualizes real-time power consumption and trends

## Key Design Principles

1. ✅ **No fake data** - All calculations based on real node_exporter metrics
2. ✅ **No hardcoded values** - Hardware specs from etcd, utilization from Prometheus
3. ✅ **Linear power model** - Simple but accurate for demonstration purposes
4. ✅ **Standard Kubernetes monitoring** - Uses official node_exporter
5. ✅ **Prometheus-native** - Exposes metrics for standard scraping and visualization

## Troubleshooting

**No metrics showing up:**
- Check if node_exporter is running: `kubectl get pods -n monitoring | grep node-exporter`
- Verify Prometheus can scrape node_exporter: Check Prometheus targets page
- Check power-monitor logs: `kubectl logs -n greenscale deployment/power-monitor`

**Power values seem wrong:**
- Verify node metadata in etcd: `curl http://localhost:8080/nodes | jq`
- Check if CPU utilization is being read correctly
- Review power-monitor logs for calculation details (set log level to DEBUG)

**Service crashes on startup:**
- Verify etcd is accessible: `kubectl get pods -n datastore`
- Verify Prometheus is accessible: `kubectl get pods -n monitoring | grep prometheus`
- Check if nodes are registered in etcd
