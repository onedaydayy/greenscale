# BMS Data Feeder - Technical Service Documentation

## Service Overview

**Service Name:** BMS Data Feeder
**Type:** Standalone Data Producer
**Language:** Python 3.11+
**Communication:** etcd (Key-Value Store)
**Port:** 9002 (Prometheus Metrics)
**Namespace:** `greenscale`

### Purpose
Simulates a Building Management System (BMS) that provides realistic HVAC zone thermal data (temperature, humidity, energy consumption) to the GreenScale platform. This service acts as a decoupled data producer, pushing zone data to etcd where it can be consumed by the `sustainability_signals` service.

### Core Responsibilities
- Generate realistic thermal data for multiple datacenter HVAC zones
- Simulate time-of-day temperature variations (warmer during business hours, cooler at night)
- Model gradual thermal drift to simulate changing datacenter loads
- Add random fluctuations for realism
- Calculate zone energy consumption based on cooling load
- Push data to etcd every 30 seconds (configurable)
- Expose Prometheus metrics for monitoring

---

## System Architecture

### Service Dependencies

**Outbound Dependencies:**
- **etcd** (Required): Distributed key-value store for thermal data
  - Endpoint: `etcd.datastore.svc.cluster.local:2379` (Kubernetes) or `localhost:2379` (local)
  - Purpose: Store HVAC zone data
  - Data written to: `/greenscale/hvac_zones/{zone_id}`

**No Inbound Dependencies:**
- This service does not expose any APIs
- No other services call this service directly
- Communication is asynchronous via etcd

**Downstream Consumers:**
- **sustainability_signals**: Reads thermal data from etcd via `thermal_provider.py`
- **decision_engine**: Consumes thermal data via sustainability_signals for placement decisions
- **consolidation_engine**: Uses thermal data for zone-aware consolidation
- **Prometheus**: Scrapes metrics for monitoring

### Communication Pattern

```
┌──────────────────┐
│  BMS Data Feeder │
│   (this service) │
└────────┬─────────┘
         │ PUT /greenscale/hvac_zones/{zone_id}
         │ JSON payload every 30s
         ▼
┌──────────────────┐
│       etcd       │  Distributed KV Store
│  Port: 2379      │  Single source of truth
└────────┬─────────┘
         │ GET /greenscale/hvac_zones/{zone_id}
         │ On-demand reads
         ▼
┌──────────────────┐
│ sustainability   │  gRPC Service
│    signals       │  GetThermalData(zone)
└────────┬─────────┘
         │ gRPC calls
         ▼
┌──────────────────┐
│ decision_engine  │  Placement decisions
│consolidation_    │  Consolidation logic
│    engine        │
└──────────────────┘
```

---

## Data Flow

### Outbound Data

#### etcd Write Operations

**Key Pattern:** `/greenscale/hvac_zones/{zone_id}`

**Value Format:** JSON string

**Payload Structure:**
```json
{
  "zone_id": "hvac-zone-1",
  "base_temperature_c": 20.0,
  "base_humidity_percent": 45.0,
  "energy_consumption_kwh": 3.5,
  "temperature_variance": 2.0,
  "humidity_variance": 5.0,
  "current_temperature_c": 21.3,
  "current_humidity_percent": 47.2,
  "last_updated": "2025-11-18T13:45:23.596168"
}
```

**Field Descriptions:**
| Field | Type | Description |
|-------|------|-------------|
| `zone_id` | string | Unique HVAC zone identifier (e.g., "hvac-zone-1") |
| `base_temperature_c` | float | Target/baseline temperature in Celsius |
| `base_humidity_percent` | float | Target/baseline humidity percentage |
| `energy_consumption_kwh` | float | Current energy consumption in kWh |
| `temperature_variance` | float | Expected temperature variance (±2°C) |
| `humidity_variance` | float | Expected humidity variance (±5%) |
| `current_temperature_c` | float | Actual current temperature in Celsius |
| `current_humidity_percent` | float | Actual current humidity percentage |
| `last_updated` | string (ISO 8601) | Timestamp of last update |

**Update Frequency:** Every 30 seconds (configurable via `UPDATE_INTERVAL_SECONDS`)

**etcd Operations:**
- `etcd_client.put(key, json_value)` - Write zone data
- No read operations (one-way data producer)

### Simulated HVAC Zones

The service simulates 4 predefined HVAC zones matching the cluster node assignments:

| Zone ID | Base Temp | Humidity | Energy | Purpose | Node Assignment |
|---------|-----------|----------|--------|---------|-----------------|
| `hvac-zone-1` | 20°C | 45% | 3.5 kWh | Cool zone - optimal for consolidation | k3s-master |
| `hvac-zone-2` | 22°C | 47% | 4.2 kWh | Medium zone - normal operation | k3s-agent1 |
| `hvac-zone-3` | 26°C | 52% | 6.8 kWh | Hot zone - avoid consolidation | k3s-agent2 |
| `default` | 22°C | 45% | 5.0 kWh | Fallback for unknown nodes | Unassigned nodes |

---

## Request/Response Flow

### Data Generation Flow

**Step 1: Initialization**
1. Service starts and connects to etcd
2. Loads zone configuration (4 zones)
3. Initializes each `HVACZoneSimulator` with base parameters
4. Starts Prometheus metrics server on port 9002
5. Enters infinite update loop

**Step 2: Update Cycle (Every 30 seconds)**
1. For each zone:
   - Calculate time-of-day effect based on current hour
   - Update temperature drift (gradual load changes)
   - Update humidity drift
   - Add random fluctuations for realism
   - Calculate energy consumption based on cooling load
   - Clamp values to realistic ranges
2. Generate zone data JSON payload
3. Push to etcd at `/greenscale/hvac_zones/{zone_id}`
4. Update Prometheus metrics
5. Log zone status
6. Sleep for `UPDATE_INTERVAL_SECONDS`

**Step 3: Thermal Simulation Logic**

**Time-of-Day Effect:**
```python
# Warmer during business hours (9am-6pm)
if 9 <= hour <= 18:
    effect = 1.5 * (1.0 - abs(hour - 14) / 5.0)  # Peak at 2pm
# Cooler at night (0am-6am)
elif 0 <= hour <= 6:
    effect = -1.0 * (1.0 - abs(hour - 4) / 3.0)  # Coolest at 4am
else:
    effect = 0.0  # Transition periods
```

**Temperature Calculation:**
```python
current_temp = (
    base_temperature
    + time_of_day_effect
    + temperature_drift  # ±2°C gradual drift
    + random.uniform(-0.5, 0.5)  # Random fluctuation
)
# Clamped to 15-30°C
```

**Energy Calculation:**
```python
cooling_load = abs(current_temp - base_temp)
current_energy = base_energy * (
    1.0 + cooling_load * 0.1 + random.uniform(-0.1, 0.1)
)
# Clamped to 1-20 kWh
```

**Step 4: Error Handling**
- Connection failures: Log error, increment error counter, continue operation
- etcd write failures: Log error, update `bms_feeder_update_errors_total` metric
- Graceful shutdown on KeyboardInterrupt

---

## Configuration

### Environment Variables

| Variable | Type | Default | Required | Description |
|----------|------|---------|----------|-------------|
| `ETCD_ENDPOINTS` | string | `localhost:2379` | Yes | etcd server address (host:port) |
| `UPDATE_INTERVAL_SECONDS` | int | `30` | No | How often to update zone data |
| `METRICS_PORT` | int | `9002` | No | Prometheus metrics HTTP server port |

### Kubernetes Configuration

**Deployment:** `deploy/k8s/k8s-greenscale.yaml`
```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: bms-data-feeder
  namespace: greenscale
spec:
  replicas: 1
  selector:
    matchLabels:
      app: bms-data-feeder
  template:
    metadata:
      labels:
        app: bms-data-feeder
    spec:
      containers:
        - name: bms-data-feeder
          image: greenscale/bms-data-feeder:dev
          ports:
            - containerPort: 9002
              name: metrics
          env:
            - name: ETCD_ENDPOINTS
              value: "etcd.datastore.svc.cluster.local:2379"
            - name: UPDATE_INTERVAL_SECONDS
              value: "30"
            - name: METRICS_PORT
              value: "9002"
```

**Service:** (for Prometheus scraping)
```yaml
apiVersion: v1
kind: Service
metadata:
  name: bms-data-feeder
  namespace: greenscale
  labels:
    app: bms-data-feeder
spec:
  ports:
    - port: 9002
      targetPort: 9002
      name: metrics
  selector:
    app: bms-data-feeder
```

---

## Prometheus Metrics

All metrics are exposed on port 9002 at `/metrics` endpoint.

### Counters

**`bms_feeder_updates_total{zone}`**
- **Type:** Counter
- **Labels:** `zone` (zone_id)
- **Description:** Total number of successful zone data updates pushed to etcd
- **Use Case:** Track update frequency per zone

**`bms_feeder_update_errors_total{zone}`**
- **Type:** Counter
- **Labels:** `zone` (zone_id)
- **Description:** Total number of failed etcd write operations per zone
- **Use Case:** Alert on persistent errors

### Gauges

**`bms_feeder_zone_temperature_celsius{zone}`**
- **Type:** Gauge
- **Labels:** `zone` (zone_id)
- **Description:** Current temperature of HVAC zone in Celsius
- **Range:** 15.0 - 30.0
- **Use Case:** Monitor thermal conditions, visualize zone temperatures

**`bms_feeder_zone_humidity_percent{zone}`**
- **Type:** Gauge
- **Labels:** `zone` (zone_id)
- **Description:** Current relative humidity of HVAC zone in percent
- **Range:** 30.0 - 60.0
- **Use Case:** Track humidity levels

**`bms_feeder_zone_energy_kwh{zone}`**
- **Type:** Gauge
- **Labels:** `zone` (zone_id)
- **Description:** Current energy consumption of HVAC zone in kWh
- **Range:** 1.0 - 20.0
- **Use Case:** Correlate energy usage with cooling load

### Example PromQL Queries

**Monitor hot zones (above 25°C):**
```promql
bms_feeder_zone_temperature_celsius > 25
```

**Total datacenter cooling energy:**
```promql
sum(bms_feeder_zone_energy_kwh)
```

**Zone update rate (should be ~1/30s = 0.033 Hz):**
```promql
rate(bms_feeder_updates_total[1m])
```

**Alert on missing updates:**
```promql
rate(bms_feeder_updates_total[2m]) == 0
```

---

## Operational Procedures

### Deployment

**Step 1: Build Docker Image**
```bash
docker build -t greenscale/bms-data-feeder:dev pkg/bms_data_feeder
```

**Step 2: Push to Registry (if using remote cluster)**
```bash
docker tag greenscale/bms-data-feeder:dev <registry>/greenscale/bms-data-feeder:dev
docker push <registry>/greenscale/bms-data-feeder:dev
```

**Step 3: Deploy to Kubernetes**
```bash
kubectl apply -f deploy/k8s/k8s-greenscale.yaml
```

**Step 4: Verify Deployment**
```bash
# Check pod status
kubectl -n greenscale get pods -l app=bms-data-feeder

# View logs
kubectl -n greenscale logs -l app=bms-data-feeder -f

# Port-forward metrics (optional)
kubectl -n greenscale port-forward svc/bms-data-feeder 9002:9002
curl http://localhost:9002/metrics | grep bms_feeder
```

### Monitoring

**Health Checks:**
1. **Pod Running:** `kubectl -n greenscale get pods -l app=bms-data-feeder`
2. **etcd Connectivity:** Check logs for connection errors
3. **Update Rate:** `rate(bms_feeder_updates_total[1m])` should be ~0.033 (1 update per 30s)
4. **Error Rate:** `rate(bms_feeder_update_errors_total[5m])` should be 0

**Expected Metrics:**
- 4 zones reporting temperature/humidity/energy
- Temperature ranges: 15-30°C
- Humidity ranges: 30-60%
- Energy ranges: 1-20 kWh

### Troubleshooting

**Problem: No metrics showing up**
- Check if pod is running: `kubectl -n greenscale get pods`
- Check metrics port: `kubectl -n greenscale port-forward svc/bms-data-feeder 9002:9002`
- Verify ServiceMonitor: `kubectl -n greenscale get servicemonitor`

**Problem: etcd connection failures**
- Verify etcd is running: `kubectl -n datastore get pods -l app=etcd`
- Check etcd endpoint in deployment: `kubectl -n greenscale get deploy bms-data-feeder -o yaml | grep ETCD_ENDPOINTS`
- Test etcd connectivity from pod:
  ```bash
  kubectl -n greenscale exec -it <pod-name> -- sh
  nc -zv etcd.datastore.svc.cluster.local 2379
  ```

**Problem: Zone data not appearing in sustainability_signals**
- Verify data in etcd:
  ```bash
  kubectl -n datastore exec -it <etcd-pod> -- etcdctl get /greenscale/hvac_zones/hvac-zone-1
  ```
- Check sustainability_signals logs for read errors
- Ensure zone IDs match (hvac-zone-1, hvac-zone-2, hvac-zone-3, default)

---

## Integration Details

### Downstream Service Integration

**sustainability_signals Service:**
- Reads zone data from etcd via `thermal_provider.py`
- Called by: `GetThermalData(zone_id)` gRPC method
- Fallback: If etcd unavailable, uses mock data

**decision_engine Service:**
- Queries sustainability_signals for thermal data
- Uses temperature in cost function for node selection
- Prefers cooler zones for new pod placements

**consolidation_engine Service:**
- Queries thermal data during consolidation analysis
- Applies zone-aware thermal penalties
- Evacuates hot zones (hvac-zone-3) first

### Data Contract

**etcd Schema:**
```
/greenscale/
  └── hvac_zones/
      ├── hvac-zone-1  (JSON value)
      ├── hvac-zone-2  (JSON value)
      ├── hvac-zone-3  (JSON value)
      └── default      (JSON value)
```

**Compatibility:**
- Zone IDs must match node HVAC zone labels in Power Management Service
- Field names are case-sensitive and must not be changed
- ISO 8601 timestamp format for `last_updated`

---

## Performance Characteristics

### Resource Usage

**CPU:** <0.1 cores (minimal computation)
**Memory:** ~50 MB (small Python process)
**Network:** ~1 KB/s (4 zones × 250 bytes × 1/30s)
**Disk:** None (stateless)

### Scalability

- **Zone Count:** Supports any number of zones (currently 4)
- **Update Frequency:** Can be increased to 1s intervals without performance issues
- **etcd Load:** Minimal (4 writes per update cycle)

### Latency

- Update cycle: 30 seconds (configurable)
- etcd write latency: <10ms (local network)
- No synchronous request/response - fully asynchronous

---

## Security Considerations

### Access Control

**etcd Access:**
- No authentication currently configured
- In production: Use etcd RBAC with client certificates
- Recommend: Create dedicated service account with write-only access to `/greenscale/hvac_zones/*`

**Prometheus Metrics:**
- Exposed on HTTP (no TLS)
- In production: Use Prometheus authentication or network policies

### Network Policies

**Recommended Kubernetes NetworkPolicy:**
```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: bms-data-feeder-policy
  namespace: greenscale
spec:
  podSelector:
    matchLabels:
      app: bms-data-feeder
  policyTypes:
    - Egress
  egress:
    - to:
      - namespaceSelector:
          matchLabels:
            name: datastore
      ports:
        - protocol: TCP
          port: 2379  # etcd
    - to:
      - namespaceSelector:
          matchLabels:
            name: monitoring
      ports:
        - protocol: TCP
          port: 9090  # Prometheus scrape
```

### Data Validation

- All numeric values clamped to realistic ranges
- ISO 8601 timestamp format enforced
- JSON serialization validated before etcd write

---

## Production Considerations

### Replacing with Real BMS

To replace this simulator with a real Building Management System:

1. **Keep the etcd schema unchanged** for compatibility
2. **Integrate with BACnet/Modbus:**
   - Install Python library: `pip install bacpypes` or `pip install minimalmodbus`
   - Read sensor data from BMS controllers
   - Map sensor IDs to HVAC zone IDs
3. **Update `bms_data.py`:**
   - Replace `HVACZoneSimulator.update()` with real sensor reads
   - Keep the same JSON payload structure
   - Maintain etcd write logic
4. **Configure sensor mapping:**
   - Environment variables for sensor IDs
   - ConfigMap for zone-to-sensor mappings
5. **Add sensor health checks:**
   - Monitor sensor connectivity
   - Alert on stale sensor data
   - Graceful degradation if sensors fail

### High Availability

**Current State:** Single replica (stateless service)

**For Production:**
- Deploy with `replicas: 2` for redundancy
- Add leader election (etcd distributed lock) to prevent duplicate writes
- Use `PodDisruptionBudget` to ensure at least 1 replica during updates

**Example Leader Election:**
```python
# Add to BMSDataFeeder.__init__()
self.lease = etcd_client.lease(ttl=30)
self.lock = etcd_client.lock("bms-feeder-leader")

# In run() method
with self.lock:
    # Only leader writes data
    ...
```

---

## Testing

### Unit Tests

**Not currently implemented**

**Recommended Test Coverage:**
- `HVACZoneSimulator.update()` - Verify temperature ranges
- `HVACZoneSimulator._calculate_time_of_day_effect()` - Time-based variations
- `BMSDataFeeder._push_zone_data()` - etcd write success/failure
- Metric counter increments

### Integration Tests

**Manual Testing:**
```bash
# 1. Start etcd locally
docker run -d --name etcd -p 2379:2379 \
  gcr.io/etcd-development/etcd:v3.5.15 \
  /usr/local/bin/etcd \
  --listen-client-urls http://0.0.0.0:2379 \
  --advertise-client-urls http://0.0.0.0:2379

# 2. Run BMS feeder
cd pkg/bms_data_feeder
pip install -r requirements.txt
python bms_data.py

# 3. Verify etcd data
docker exec etcd etcdctl get /greenscale/hvac_zones/hvac-zone-1

# 4. Check metrics
curl http://localhost:9002/metrics | grep bms_feeder
```

### Load Testing

**Not applicable** - Service generates data at fixed rate (30s intervals), no external requests to handle.

---

## Changelog

**Version 1.0.0** (Current)
- Initial implementation
- 4 HVAC zones simulated
- 30-second update interval
- Prometheus metrics
- Time-of-day thermal variations
- Energy consumption modeling

---

## Related Documentation

- **Main README:** `pkg/bms_data_feeder/README.md`
- **Sustainability Signals Setup:** `pkg/sustainability_signals/docs/quickstart_bms.md`
- **Sustainability Signals README:** `pkg/sustainability_signals/README.md`
- **Project Documentation:** `CLAUDE.md`
- **etcd Documentation:** https://etcd.io/docs/
