# BMS Data Feeder - Quick Start Guide

## 📋 Overview

The **BMS Data Feeder** is a fake Building Management System that simulates realistic HVAC zone thermal data for the GreenScale platform. It continuously generates temperature, humidity, and energy consumption data for multiple datacenter zones and stores them in etcd for consumption by the Sustainability Signals service.

---

## 🎯 Features

- ✅ **Realistic Simulation**: Time-of-day variations, gradual drift, random fluctuations
- ✅ **Multiple Zones**: Simulates 5 HVAC zones with different thermal characteristics
- ✅ **Continuous Updates**: Pushes data to etcd every 30 seconds (configurable)
- ✅ **Prometheus Metrics**: Exposes zone temperature, humidity, and energy metrics
- ✅ **Mock Mode**: Works without etcd for development/demos
- ✅ **Production Ready**: Kubernetes deployment included

---

## 🚀 Quick Start

### **Prerequisites**

- Python 3.8+
- Docker (for etcd)
- Required packages: `etcd3`, `prometheus_client`

### **Step 1: Install Dependencies**

```bash
cd pkg/sustainability_signals
pip install etcd3 prometheus_client
```

### **Step 2: Start etcd (Optional)**

```powershell
# Start etcd container
docker run -d --name etcd `
  -p 2379:2379 `
  -p 2380:2380 `
  gcr.io/etcd-development/etcd:v3.5.15 `
  /usr/local/bin/etcd `
  --listen-client-urls http://0.0.0.0:2379 `
  --advertise-client-urls http://0.0.0.0:2379

# Verify etcd is running
docker ps | findstr etcd
```

**Note:** If etcd is not available, the service will automatically run in **mock mode**.

### **Step 3: Start BMS Data Feeder**

```powershell
cd pkg/sustainability_signals
python bms_data.py
```

**Expected Output:**
```
2025-11-11 16:46:45 - INFO - BMS Data Feeder metrics server on :9002
2025-11-11 16:46:45 - INFO - Connecting to etcd at localhost:2379
2025-11-11 16:46:45 - INFO - Successfully connected to etcd at localhost:2379
2025-11-11 16:46:45 - INFO - BMSDataFeeder initialized (update interval: 30s)
============================================================
BMS Data Feeder Service Started
============================================================
Simulating 5 HVAC zones:
  - z0: 22.0°C, 45.0% humidity
  - z1: 24.0°C, 50.0% humidity
  - z2: 21.0°C, 42.0% humidity
  - z3: 26.0°C, 55.0% humidity
  - z4: 20.0°C, 40.0% humidity
Update interval: 30 seconds
Metrics: http://localhost:9002/metrics
============================================================

=== Update cycle 1 ===
Zone z0: 23.2°C, 45.6% humidity, 5.91 kWh
Zone z1: 25.3°C, 50.2% humidity, 6.37 kWh
Zone z2: 21.5°C, 43.6% humidity, 5.31 kWh
Zone z3: 27.0°C, 54.8% humidity, 7.62 kWh
Zone z4: 20.8°C, 39.9% humidity, 4.82 kWh
```

---

## 🔧 Configuration

### **Environment Variables**

| Variable | Default | Description |
|----------|---------|-------------|
| `ETCD_ENDPOINTS` | `localhost:2379` | etcd server address |
| `UPDATE_INTERVAL_SECONDS` | `30` | How often to update zone data |
| `METRICS_PORT` | `9002` | Prometheus metrics port |

### **Example: Custom Configuration**

```powershell
# Update every 10 seconds, use different etcd
$env:ETCD_ENDPOINTS="192.168.1.100:2379"
$env:UPDATE_INTERVAL_SECONDS="10"
$env:METRICS_PORT="9002"

python bms_data.py
```

---

## 🌡️ HVAC Zones

The BMS feeder simulates 5 datacenter zones with different thermal characteristics:

| Zone ID | Base Temp | Humidity | Energy | Purpose |
|---------|-----------|----------|--------|----------|
| `z0` | 22°C | 45% | 5.0 kWh | Optimal zone |
| `z1` | 24°C | 50% | 5.5 kWh | Slightly warm |
| `z2` | 21°C | 42% | 4.8 kWh | Cool zone (good for consolidation) |
| `z3` | 26°C | 55% | 6.5 kWh | **Hot zone (avoid consolidation)** |
| `z4` | 20°C | 40% | 4.5 kWh | Cold zone (ideal for workloads) |

### **Thermal Behavior**

- **Time-of-Day Effect**: Warmer during business hours (9am-6pm), cooler at night
- **Gradual Drift**: Simulates load changes (±2°C, ±5% humidity)
- **Random Fluctuations**: Adds realism (±0.5°C, ±2% humidity)
- **Energy Variation**: Varies with cooling load

---

## 📊 Prometheus Metrics

### **Available Metrics**

```prometheus
# Total updates per zone (counter)
bms_feeder_updates_total{zone="z0"} 42.0

# Current zone temperature (gauge)
bms_feeder_zone_temperature_celsius{zone="z0"} 23.2

# Current zone humidity (gauge)
bms_feeder_zone_humidity_percent{zone="z0"} 45.6

# Current energy consumption (gauge)
bms_feeder_zone_energy_kwh{zone="z0"} 5.91

# Update errors (counter)
bms_feeder_update_errors_total{zone="z0"} 0.0
```

### **Access Metrics**

```powershell
# View all metrics
curl http://localhost:9002/metrics

# Filter BMS metrics only
curl http://localhost:9002/metrics | Select-String "bms_feeder"
```

---

## 🧪 Testing & Verification

### **Test 1: Verify Metrics Endpoint**

```powershell
curl http://localhost:9002/metrics | Select-String "bms_feeder_zone_temperature"
```

**Expected:** Temperature data for all 5 zones

### **Test 2: Check etcd Storage**

```powershell
# Get zone z0 data
docker exec etcd etcdctl get /greenscale/hvac_zones/z0

# List all zones
docker exec etcd etcdctl get /greenscale/hvac_zones/ --prefix
```

**Expected Output:**
```json
/greenscale/hvac_zones/z0
{"zone_id": "z0", "base_temperature_c": 22.0, "current_temperature_c": 23.2, "current_humidity_percent": 45.6, "energy_consumption_kwh": 5.91, "last_updated": "2025-11-11T17:16:47.596168"}
```

### **Test 3: Verify Prometheus Scraping**

1. Open Prometheus UI: `http://localhost:9090/targets`
2. Look for `bms-data-feeder` target
3. Status should be **UP**

### **Test 4: Query in Prometheus**

Open `http://localhost:9090/graph` and run:

```promql
# Current temperatures
bms_feeder_zone_temperature_celsius

# Hot zone temperature
bms_feeder_zone_temperature_celsius{zone="z3"}

# Total updates
sum(bms_feeder_updates_total)

# Energy consumption by zone
bms_feeder_zone_energy_kwh
```

### **Test 5: Watch Real-Time Updates**

```powershell
# Watch temperature changes every 5 seconds
while ($true) {
    Clear-Host
    Write-Host "=== BMS Temperatures ($(Get-Date -Format 'HH:mm:ss')) ==="
    curl -s http://localhost:9002/metrics | Select-String "bms_feeder_zone_temperature"
    Start-Sleep -Seconds 5
}
```

Press `Ctrl+C` to stop.

---

## 🔗 Integration with Sustainability Signals

### **Architecture**

```
┌─────────────────────┐
│  BMS Data Feeder    │  (bms_data.py)
│  - Simulates zones  │
│  - Generates data   │
└──────────┬──────────┘
           │ Writes every 30s
           ▼
┌─────────────────────┐
│       etcd          │  (Key-Value Store)
│  /greenscale/       │
│    hvac_zones/z0    │
│    hvac_zones/z1    │
└──────────┬──────────┘
           │ Reads on demand
           ▼
┌─────────────────────┐
│ Sustainability      │  (server.py)
│ Signals Service     │
│  thermal_provider   │
└──────────┬──────────┘
           │ gRPC: GetThermalData
           ▼
┌─────────────────────┐
│ Consolidation       │
│ Engine              │
└─────────────────────┘
```

### **Test End-to-End Integration**

**Terminal 1: BMS Data Feeder (already running)**
```powershell
cd pkg/sustainability_signals
python bms_data.py
```

**Terminal 2: Sustainability Signals**
```powershell
cd pkg/sustainability_signals
python server.py
```

**Terminal 3: Query Thermal Data**
```powershell
# Query zone z0
grpcurl -plaintext -d '{"zone":"z0"}' localhost:50053 SustainabilitySignals/GetThermalData

# Query hot zone z3
grpcurl -plaintext -d '{"zone":"z3"}' localhost:50053 SustainabilitySignals/GetThermalData
```

**Expected Response:**
```json
{
  "temperature_c": 23.2,
  "humidity_percent": 45.6,
  "source": "etcd-hvac-config"
}
```

---

## ☸️ Kubernetes Deployment

### **Deploy to Kubernetes**

```bash
# Apply the deployment
kubectl apply -f deploy/k8s/k8s-greenscale.yaml

# Check BMS pod status
kubectl get pods -n greenscale | grep bms-data-feeder

# View logs
kubectl logs -n greenscale -l app=bms-data-feeder -f

# Check metrics service
kubectl get svc -n greenscale bms-data-feeder
```

### **Port Forward for Testing**

```bash
# Forward metrics port
kubectl port-forward -n greenscale svc/bms-data-feeder 9002:9002

# Access metrics
curl http://localhost:9002/metrics
```

---

## 🔍 Troubleshooting

### **Issue: etcd Connection Failed**

**Symptom:**
```
WARNING - Failed to connect to etcd: etcd connection failed
WARNING - Running in MOCK MODE - data will not be persisted
```

**Solution:**
- This is **normal** if etcd is not running
- Service continues in mock mode (perfect for demos)
- To use real etcd, start it with Docker (see Step 2)

### **Issue: Port 9002 Already in Use**

**Solution:**
```powershell
# Find process using port 9002
netstat -ano | findstr :9002

# Kill the process or use different port
$env:METRICS_PORT="9003"
python bms_data.py
```

### **Issue: Metrics Not Updating**

**Check:**
1. BMS feeder is running (check terminal)
2. Update interval hasn't elapsed (default 30s)
3. Check logs for errors

### **Issue: Prometheus Not Scraping**

**Solution:**
1. Check `monitoring/prometheus.yml` has BMS target
2. Restart Prometheus: `docker-compose restart prometheus`
3. Verify target in UI: `http://localhost:9090/targets`

---

## 📈 Prometheus Configuration

### **Add to prometheus.yml**

```yaml
scrape_configs:
  # BMS Data Feeder metrics
  - job_name: 'bms-data-feeder'
    static_configs:
      - targets: ['host.docker.internal:9002']  # For local development
        labels:
          service: 'bms-data-feeder'
          component: 'hvac-simulator'
```

### **Useful Prometheus Queries**

```promql
# Average temperature across all zones
avg(bms_feeder_zone_temperature_celsius)

# Hottest zone
max(bms_feeder_zone_temperature_celsius)

# Total energy consumption
sum(bms_feeder_zone_energy_kwh)

# Update rate (should be ~1 every 30s)
rate(bms_feeder_updates_total[1m])

# Zones above 25°C (too hot for consolidation)
bms_feeder_zone_temperature_celsius > 25
```

---

## 🎯 Use Cases

### **1. Development & Testing**
- Run in mock mode (no etcd needed)
- Test thermal-aware scheduling
- Validate consolidation logic

### **2. Demo & Presentation**
- Show realistic HVAC data
- Demonstrate thermal awareness
- Visualize in Grafana dashboards

### **3. Production Simulation**
- Connect to real etcd cluster
- Integrate with Kubernetes
- Feed data to consolidation engine

---

## 📝 Key Files

| File | Purpose |
|------|----------|
| `bms_data.py` | Main BMS feeder service |
| `thermal_provider.py` | Reads thermal data from etcd |
| `server.py` | Sustainability Signals gRPC server |
| `deploy/k8s/k8s-greenscale.yaml` | Kubernetes deployment |
| `monitoring/prometheus.yml` | Prometheus scrape config |

---

## ✅ Success Checklist

Your BMS integration is working if:

- [ ] `curl http://localhost:9002/metrics` returns BMS metrics
- [ ] All 5 zones (z0-z4) are reporting
- [ ] Prometheus targets shows `bms-data-feeder` as **UP**
- [ ] `etcdctl get` shows zone data in etcd
- [ ] Metrics update every 30 seconds
- [ ] `grpcurl GetThermalData` returns real temperatures
- [ ] No errors in BMS feeder logs
- [ ] Temperature values change over time

---

## 🚀 Next Steps

1. ✅ **BMS Data Feeder** - Running and generating data
2. ⏭️ **Start Sustainability Signals** - `python server.py`
3. ⏭️ **Start Consolidation Engine** - Use thermal data for decisions
4. ⏭️ **Configure Grafana** - Visualize HVAC metrics
5. ⏭️ **Deploy to Kubernetes** - Production deployment

---

## 📚 Additional Resources

- **Main README**: `pkg/sustainability_signals/README.md`
- **Consolidation Engine**: `pkg/consolidation_engine/INFO.md`
- **Kubernetes Setup**: `docs/SETUP.md`
- **Port Forwarding**: `docs/PORT_FORWARD.md`

---

## 🎉 Summary

Your **BMS Data Feeder** provides:
- ✅ Realistic HVAC zone simulation
- ✅ Continuous data updates to etcd
- ✅ Prometheus metrics exposure
- ✅ Integration with Sustainability Signals
- ✅ Production-ready Kubernetes deployment

**The fake BMS system is indistinguishable from a real one!** 🌡️
