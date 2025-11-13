# BMS Data Feeder

A fake Building Management System (BMS) that simulates realistic HVAC zone thermal data for the GreenScale platform.

## Purpose

This service acts as a **data producer** in the GreenScale sustainability signals pipeline:

```
BMS Data Feeder → etcd → Sustainability Signals Service → Decision/Consolidation Engines
  (this service)   (storage)   (consumer)                  (clients)
```

It continuously generates realistic thermal data for multiple datacenter HVAC zones and pushes it to etcd, where it can be consumed by the `sustainability_signals` service.

## Architecture

### Standalone Service
- **No code dependencies** on other GreenScale services
- **Communicates only via etcd** (decoupled architecture)
- Runs as an independent pod in Kubernetes
- Lightweight container with minimal dependencies

### Data Contract
Writes to etcd at: `/greenscale/hvac_zones/{zone_id}`

**Data structure:**
```json
{
  "zone_id": "z0",
  "base_temperature_c": 22.0,
  "base_humidity_percent": 45.0,
  "energy_consumption_kwh": 5.91,
  "temperature_variance": 2.0,
  "humidity_variance": 5.0,
  "current_temperature_c": 23.2,
  "current_humidity_percent": 45.6,
  "last_updated": "2025-11-11T17:16:47.596168"
}
```

## Features

### Realistic Simulation
- **Time-of-day effects**: Warmer during business hours (9am-6pm), coolest at 4am
- **Gradual drift**: Simulates changing datacenter loads (±2°C, ±5% humidity)
- **Random fluctuations**: Adds realism (±0.5°C, ±2% humidity)
- **Energy consumption**: Varies with cooling load (proportional to temperature deviation)
- **Realistic constraints**: Clamps to datacenter ranges (15-30°C, 30-60% humidity)

### Default Zone Configuration
Simulates 4 datacenter HVAC zones matching `setup/init-hvac-zones.sh`:

| Zone | Temperature | Humidity | Energy | Profile | Node Assignment |
|------|-------------|----------|--------|---------|-----------------|
| hvac-zone-1 | 20°C | 45% | 3.5 kWh | Cool zone - optimal for consolidation | k3s-master |
| hvac-zone-2 | 22°C | 47% | 4.2 kWh | Medium zone - normal operation | k3s-agent1 |
| hvac-zone-3 | 26°C | 52% | 6.8 kWh | Hot zone - prioritize evacuation | k3s-agent2 |
| default | 22°C | 45% | 5.0 kWh | Default fallback zone | Unknown nodes |

These zone IDs and parameters exactly match the HVAC zone initialization script, ensuring consistency across the entire GreenScale system.

### Observability
Exposes Prometheus metrics on port 9002:
- `bms_feeder_zone_temperature_celsius{zone}` - Current temperature per zone
- `bms_feeder_zone_humidity_percent{zone}` - Current humidity per zone
- `bms_feeder_zone_energy_kwh{zone}` - Current energy consumption per zone
- `bms_feeder_updates_total{zone}` - Total updates per zone
- `bms_feeder_update_errors_total{zone}` - Update errors per zone

## Configuration

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `ETCD_ENDPOINTS` | `localhost:2379` | etcd server address |
| `UPDATE_INTERVAL_SECONDS` | `30` | How often to update zone data |
| `METRICS_PORT` | `9002` | Prometheus metrics port |

## Building

### Docker Build
```bash
docker build -t greenscale/bms-data-feeder:dev pkg/bms_data_feeder
```

### Docker Compose
```bash
docker compose build bms-data-feeder
```

## Deployment

### Kubernetes
Deployed in the `greenscale` namespace via `deploy/k8s/k8s-greenscale.yaml`:

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: bms-data-feeder
  namespace: greenscale
spec:
  replicas: 1
  template:
    spec:
      containers:
        - name: bms-data-feeder
          image: greenscale/bms-data-feeder:dev
          env:
            - name: ETCD_ENDPOINTS
              value: "etcd.datastore.svc.cluster.local:2379"
            - name: UPDATE_INTERVAL_SECONDS
              value: "30"
            - name: METRICS_PORT
              value: "9002"
```

**ServiceMonitor** for Prometheus scraping is defined in `deploy/monitoring/servicemonitors.yaml`.

### Check Deployment
```bash
# View pod status
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale get pods -l app=bms-data-feeder

# View logs
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale logs -l app=bms-data-feeder -f

# Port-forward metrics
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale port-forward svc/bms-data-feeder 9002:9002

# View metrics
curl http://localhost:9002/metrics | grep bms_feeder
```

## Local Development

### Prerequisites
- Python 3.11+
- etcd running on localhost:2379 (or set `ETCD_ENDPOINTS`)

### Run Locally
```bash
cd pkg/bms_data_feeder
pip install -r requirements.txt
python bms_data.py
```

### Run with Docker
```bash
# Start etcd
docker run -d --name etcd -p 2379:2379 \
  gcr.io/etcd-development/etcd:v3.5.15 \
  /usr/local/bin/etcd \
  --listen-client-urls http://0.0.0.0:2379 \
  --advertise-client-urls http://0.0.0.0:2379

# Start BMS feeder
docker run -d --name bms-feeder -p 9002:9002 \
  -e ETCD_ENDPOINTS=host.docker.internal:2379 \
  greenscale/bms-data-feeder:dev
```

## Monitoring

### PromQL Queries

**Current zone temperatures:**
```promql
bms_feeder_zone_temperature_celsius
```

**Hot zone temperature (should be around 26°C):**
```promql
bms_feeder_zone_temperature_celsius{zone="hvac-zone-3"}
```

**Zones above 25°C (too hot for consolidation):**
```promql
bms_feeder_zone_temperature_celsius > 25
```

**Update rate (should be ~1 every 30s per zone):**
```promql
rate(bms_feeder_updates_total[1m])
```

**Total datacenter energy consumption:**
```promql
sum(bms_feeder_zone_energy_kwh)
```

## Integration with Sustainability Signals

The `sustainability_signals` service reads this data from etcd via its `thermal_provider.py` module:

1. **BMS feeder** writes zone data to etcd every 30 seconds
2. **etcd** stores the current state of all zones
3. **sustainability_signals** reads zone configs on-demand when clients request thermal data
4. **decision_engine** and **consolidation_engine** use thermal data for scheduling decisions

### Data Flow
```
┌─────────────────────┐
│  bms_data.py        │  Generates zone data
│  Update every 30s   │  Writes to etcd
└──────────┬──────────┘
           │ PUT /greenscale/hvac_zones/{zone}
           ▼
┌─────────────────────┐
│  etcd               │  Key-value store
│  Single source      │  Decoupled storage
└──────────┬──────────┘
           │ GET /greenscale/hvac_zones/{zone}
           ▼
┌─────────────────────┐
│ sustainability      │  gRPC service
│ signals service     │  GetThermalData RPC
└──────────┬──────────┘
           │ gRPC: GetThermalData(zone="z0")
           ▼
┌─────────────────────┐
│ decision_engine /   │  Uses thermal data
│ consolidation_engine│  for scheduling
└─────────────────────┘
```

## Production Considerations

This is a **simulation service** for development and testing. In production:

- Replace with real BMS integration (e.g., BACnet, Modbus)
- Keep the same etcd schema for compatibility
- Update `sustainability_signals` service to use real data source
- Maintain the decoupled architecture (etcd as intermediary)

## Related Documentation

- **Setup guide**: `pkg/sustainability_signals/docs/quickstart_bms.md`
- **Sustainability signals**: `pkg/sustainability_signals/README.md`
- **Project docs**: `CLAUDE.md`
