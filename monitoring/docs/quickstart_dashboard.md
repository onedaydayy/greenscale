# GreenScale Grafana Dashboard Quickstart Guide

Complete guide for setting up and accessing the GreenScale monitoring dashboard with BMS (Building Management System) integration.

---

## 📋 Table of Contents

1. [Overview](#overview)
2. [Prerequisites](#prerequisites)
3. [BMS Data Feeder Setup](#bms-data-feeder-setup)
4. [Kubernetes Deployment](#kubernetes-deployment)
5. [Prometheus Configuration](#prometheus-configuration)
6. [Grafana Access](#grafana-access)
7. [Data Flow Architecture](#data-flow-architecture)
8. [Verification](#verification)
9. [Troubleshooting](#troubleshooting)

---

## 🎯 Overview

The GreenScale monitoring stack consists of:

- **BMS Data Feeder**: Simulates HVAC zone thermal data (temperature, humidity, energy)
- **Prometheus**: Collects and stores metrics from all GreenScale services
- **Grafana**: Visualizes metrics in real-time dashboards
- **etcd**: Stores HVAC zone configuration and state

**Supported Deployment Modes:**
- Docker Compose (local development)
- Kubernetes (production)

---

## ✅ Prerequisites

### Required Tools

```powershell
# Verify installations
docker --version
kubectl version --client
kind version
```

### Running Services

- Kubernetes cluster (kind/minikube/k3s)
- etcd deployed in `datastore` namespace
- Prometheus Operator installed in `monitoring` namespace

---

## 🏗️ BMS Data Feeder Setup

### Step 1: Create Dockerfile

The BMS feeder requires a specific Dockerfile with compatible protobuf version:

**File:** `pkg/sustainability_signals/Dockerfile.bms`

```dockerfile
FROM python:3.11-slim

WORKDIR /app

# Install dependencies with compatible protobuf version
RUN pip install --no-cache-dir \
    protobuf==3.20.3 \
    etcd3 \
    prometheus_client

# Copy BMS data feeder script
COPY bms_data.py /app/

# Expose Prometheus metrics port
EXPOSE 9002

# Run the BMS data feeder
CMD ["python", "bms_data.py"]
```

### Step 2: Build Docker Image

```powershell
# Navigate to the directory
cd "pkg/sustainability_signals"

# Build the Docker image
docker build -t greenscale/bms-data-feeder:dev -f Dockerfile.bms .

# Verify image was created
docker images | findstr bms-data-feeder
```

### Step 3: Load Image into Kubernetes

```powershell
# Load image into kind cluster
kind load docker-image greenscale/bms-data-feeder:dev --name greenscale

# Verify image is loaded
docker exec -it greenscale-control-plane crictl images | findstr bms-data-feeder
```

---

## ☸️ Kubernetes Deployment

### Step 1: Deploy BMS Data Feeder

The BMS deployment is defined in `deploy/k8s/k8s-greenscale.yaml`:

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
        imagePullPolicy: Never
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
---
apiVersion: v1
kind: Service
metadata:
  name: bms-data-feeder
  namespace: greenscale
spec:
  selector:
    app: bms-data-feeder
  ports:
  - port: 9002
    targetPort: 9002
    name: metrics
```

**Apply the deployment:**

```powershell
# Apply Kubernetes manifests
kubectl apply -f deploy/k8s/k8s-greenscale.yaml

# Check deployment status
kubectl get pods -n greenscale | findstr bms

# Expected output:
# bms-data-feeder-59ddf7f4f-xxxxx   1/1   Running   0   30s
```

### Step 2: Verify BMS Pod

```powershell
# Check pod logs
kubectl logs -n greenscale -l app=bms-data-feeder --tail=30

# Expected output:
# 2025-11-11 14:51:40 - INFO - BMS Data Feeder Service Started
# 2025-11-11 14:51:40 - INFO - Simulating 5 HVAC zones:
# 2025-11-11 14:51:40 - INFO -   - z0: 22.0°C, 45.0% humidity
# 2025-11-11 14:51:40 - INFO -   - z1: 24.0°C, 50.0% humidity
# ...

# Verify service
kubectl get svc -n greenscale bms-data-feeder

# Expected output:
# NAME              TYPE        CLUSTER-IP     EXTERNAL-IP   PORT(S)    AGE
# bms-data-feeder   ClusterIP   10.96.231.42   <none>        9002/TCP   5m
```

---

## 📊 Prometheus Configuration

### Step 1: Create ServiceMonitor

Prometheus uses ServiceMonitors to discover scrape targets.

**File:** `deploy/monitoring/servicemonitors.yaml`

```yaml
apiVersion: monitoring.coreos.com/v1
kind: ServiceMonitor
metadata:
  name: greenscale-bms-data-feeder
  namespace: monitoring
  labels:
    release: monitoring
spec:
  namespaceSelector:
    matchNames: ["greenscale"]
  selector:
    matchLabels:
      app: bms-data-feeder
  endpoints:
    - port: metrics
      interval: 30s
```

### Step 2: Apply ServiceMonitor

```powershell
# Apply ServiceMonitor
kubectl apply -f deploy/monitoring/servicemonitors.yaml

# Verify ServiceMonitor was created
kubectl get servicemonitor -n monitoring | findstr bms

# Expected output:
# greenscale-bms-data-feeder   30s
```

### Step 3: Verify Prometheus Scraping

```powershell
# Port forward Prometheus
kubectl port-forward -n monitoring svc/monitoring-kube-prometheus-prometheus 9091:9090

# Open Prometheus UI
start http://localhost:9091
```

**In Prometheus UI:**

1. Go to **Status** → **Targets**
2. Search for `greenscale-bms-data-feeder`
3. Verify status is **UP** (1/1 up)
4. Endpoint should be: `http://10.244.0.x:9002/metrics`

**Test metrics query:**

1. Go to **Graph** tab
2. Query: `bms_feeder_zone_temperature_celsius`
3. Click **Execute**
4. Should see 5 series (z0-z4) with temperature values

---

## 🎨 Grafana Access

### Option 1: Kubernetes Grafana (Recommended)

#### Step 1: Port Forward Grafana

```powershell
# Port forward Grafana service
kubectl port-forward -n monitoring svc/monitoring-grafana 3001:80

# Open Grafana
start http://localhost:3001
```

#### Step 2: Get Admin Password

```powershell
# Retrieve admin password from secret
kubectl get secret -n monitoring monitoring-grafana -o jsonpath="{.data.admin-password}" | ForEach-Object { [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String($_)) }
```

**Login credentials:**
- Username: `admin`
- Password: (output from command above)

#### Step 3: Configure Prometheus Data Source

1. Go to **Configuration** (⚙️) → **Data sources**
2. Click **Add data source**
3. Select **Prometheus**
4. Configure:
   - **Name:** `Prometheus`
   - **URL:** `http://monitoring-kube-prometheus-prometheus.monitoring.svc.cluster.local:9090`
   - Leave other settings as default
5. Click **Save & Test**
6. Should show: ✅ "Data source is working"

#### Step 4: Import Dashboard

1. Click **+** (Create) → **Import**
2. Click **Upload JSON file**
3. Select: `monitoring/grafana-dashboard.json`
4. Select **Prometheus** as data source
5. Click **Import**

### Option 2: Docker Compose Grafana (Development)

```powershell
# Start Grafana with Docker Compose
cd monitoring
docker-compose up -d grafana

# Open Grafana
start http://localhost:3000
```

**Login credentials:**
- Username: `admin`
- Password: `greenscale`

**Note:** Docker Grafana requires local BMS feeder running on `localhost:9002`

---

## 🔄 Data Flow Architecture

### Complete Pipeline

```
┌─────────────────────────────────────────────────────────┐
│ 1. BMS Data Feeder Pod (greenscale namespace)           │
│    - Simulates 5 HVAC zones (z0-z4)                     │
│    - Generates temperature, humidity, energy data       │
│    - Exposes /metrics on :9002                          │
│    - Updates every 30 seconds                           │
│    - Pushes data to etcd                                │
└────────────────────┬────────────────────────────────────┘
                     │
                     │ HTTP GET /metrics (every 30s)
                     ▼
┌─────────────────────────────────────────────────────────┐
│ 2. Prometheus (monitoring namespace)                    │
│    - ServiceMonitor discovers BMS service               │
│    - Scrapes http://10.244.0.x:9002/metrics             │
│    - Stores time-series data in TSDB                    │
│    - Retention: 15 days (default)                       │
└────────────────────┬────────────────────────────────────┘
                     │
                     │ PromQL queries
                     ▼
┌─────────────────────────────────────────────────────────┐
│ 3. Grafana (monitoring namespace)                       │
│    - Queries Prometheus via PromQL                      │
│    - Renders dashboard panels                           │
│    - Auto-refresh every 5s                              │
│    - Accessible at localhost:3001                       │
└─────────────────────────────────────────────────────────┘
```

### BMS Metrics Exposed

| Metric Name | Type | Description | Labels |
|-------------|------|-------------|--------|
| `bms_feeder_zone_temperature_celsius` | Gauge | Zone temperature in Celsius | `zone` |
| `bms_feeder_zone_humidity_percent` | Gauge | Zone humidity percentage | `zone` |
| `bms_feeder_zone_energy_kwh` | Gauge | Zone energy consumption in kWh | `zone` |
| `bms_feeder_updates_total` | Counter | Total number of updates | - |
| `bms_feeder_update_errors_total` | Counter | Total number of update errors | - |

### Simulated HVAC Zones

| Zone ID | Base Temperature | Base Humidity | Base Energy |
|---------|------------------|---------------|-------------|
| z0 | 22°C | 45% | 5.0 kWh |
| z1 | 24°C | 50% | 6.0 kWh |
| z2 | 21°C | 42% | 4.5 kWh |
| z3 | 26°C | 55% | 7.0 kWh |
| z4 | 20°C | 40% | 4.0 kWh |

**Note:** Values fluctuate ±10% to simulate realistic behavior.

---

## ✅ Verification

### End-to-End Verification Steps

#### 1. Verify BMS Pod is Running

```powershell
# Check pod status
kubectl get pods -n greenscale -l app=bms-data-feeder

# Expected: STATUS = Running, READY = 1/1

# Check recent logs
kubectl logs -n greenscale -l app=bms-data-feeder --tail=10

# Expected output:
# 2025-11-11 14:59:06 - INFO - Zone z0: 23.4°C, 46.0% humidity, 5.45 kWh
# 2025-11-11 14:59:06 - INFO - Zone z1: 25.2°C, 48.5% humidity, 6.58 kWh
# ...
```

#### 2. Verify Prometheus is Scraping

```powershell
# Port forward Prometheus
kubectl port-forward -n monitoring svc/monitoring-kube-prometheus-prometheus 9091:9090

# Open Prometheus
start http://localhost:9091
```

**In Prometheus UI:**

1. **Check Targets:**
   - Go to **Status** → **Targets**
   - Find `serviceMonitor/monitoring/greenscale-bms-data-feeder/0`
   - Status should be: **UP** (1/1 up)
   - Last scrape: < 30s ago

2. **Query Metrics:**
   - Go to **Graph**
   - Query: `bms_feeder_zone_temperature_celsius`
   - Click **Execute**
   - Should return 5 series with current values

3. **Verify Data Consistency:**
   ```promql
   # Compare with BMS logs
   bms_feeder_zone_temperature_celsius{zone="z0"}
   ```
   - Value should match recent BMS log output

#### 3. Verify Grafana Dashboard

```powershell
# Port forward Grafana
kubectl port-forward -n monitoring svc/monitoring-grafana 3001:80

# Open Grafana
start http://localhost:3001
```

**In Grafana:**

1. Navigate to **GreenScale Energy Management Dashboard**
2. Check **HVAC Zone Monitoring** section
3. Verify panels show data:
   - **Zone Temperatures**: Line graph with 5 zones
   - **Temperature Trends**: Time series for each zone
   - **HVAC Energy Consumption**: Bar chart
   - **HVAC Zone Humidity**: Gauge panel

4. **Data should update every 5 seconds**

---

## 🔧 Troubleshooting

### Issue 1: BMS Pod CrashLoopBackOff

**Symptom:**
```powershell
kubectl get pods -n greenscale | findstr bms
# bms-data-feeder-xxx   0/1   CrashLoopBackOff   5   5m
```

**Solution:**

```powershell
# Check logs for error
kubectl logs -n greenscale -l app=bms-data-feeder

# Common error: Protobuf version conflict
# Error: "Descriptors cannot be created directly"

# Fix: Rebuild image with protobuf==3.20.3
cd pkg/sustainability_signals
docker build -t greenscale/bms-data-feeder:dev -f Dockerfile.bms .
kind load docker-image greenscale/bms-data-feeder:dev --name greenscale
kubectl delete pod -n greenscale -l app=bms-data-feeder
```

### Issue 2: Prometheus Not Scraping BMS

**Symptom:**
- Prometheus Targets shows BMS as **DOWN**
- Query `bms_feeder_zone_temperature_celsius` returns no data

**Solution:**

```powershell
# 1. Verify ServiceMonitor exists
kubectl get servicemonitor -n monitoring greenscale-bms-data-feeder

# 2. Check ServiceMonitor labels match Prometheus selector
kubectl get servicemonitor -n monitoring greenscale-bms-data-feeder -o yaml

# 3. Verify BMS service exists
kubectl get svc -n greenscale bms-data-feeder

# 4. Check BMS pod is exposing metrics
kubectl port-forward -n greenscale svc/bms-data-feeder 9002:9002
curl http://localhost:9002/metrics

# Should return Prometheus metrics format
```

### Issue 3: Grafana Shows No Data

**Symptom:**
- Dashboard panels show "No data"
- Queries return empty results

**Solution:**

```powershell
# 1. Check Prometheus data source is configured
# In Grafana: Configuration → Data sources → Prometheus
# URL should be: http://monitoring-kube-prometheus-prometheus.monitoring.svc.cluster.local:9090

# 2. Test data source connection
# Click "Save & Test" - should show green checkmark

# 3. Verify Prometheus has data
kubectl port-forward -n monitoring svc/monitoring-kube-prometheus-prometheus 9091:9090
start http://localhost:9091
# Query: bms_feeder_zone_temperature_celsius

# 4. Check dashboard queries use correct metric names
# Edit panel → Query should be: bms_feeder_zone_temperature_celsius
```

### Issue 4: Multiple BMS Instances Running

**Symptom:**
- Dashboard shows inconsistent data
- Values don't match BMS pod logs

**Solution:**

```powershell
# Check if local BMS script is running
netstat -ano | findstr :9002

# If you see LISTENING on 0.0.0.0:9002, find the process
Get-Process python

# Stop local BMS process
Stop-Process -Id <PID> -Force

# Verify only Kubernetes BMS is running
kubectl get pods -n greenscale -l app=bms-data-feeder
```

### Issue 5: Port Forward Connection Refused

**Symptom:**
```
kubectl port-forward -n monitoring svc/monitoring-grafana 3001:80
Error: unable to listen on port 3001: port already in use
```

**Solution:**

```powershell
# Find process using the port
netstat -ano | findstr :3001

# Kill the process or use a different port
kubectl port-forward -n monitoring svc/monitoring-grafana 3002:80
```

---

## 📝 Quick Reference Commands

### BMS Management

```powershell
# View BMS logs
kubectl logs -n greenscale -l app=bms-data-feeder -f

# Restart BMS pod
kubectl rollout restart deployment -n greenscale bms-data-feeder

# Scale BMS replicas
kubectl scale deployment -n greenscale bms-data-feeder --replicas=1

# Delete BMS pod (will be recreated)
kubectl delete pod -n greenscale -l app=bms-data-feeder
```

### Prometheus Access

```powershell
# Port forward Prometheus
kubectl port-forward -n monitoring svc/monitoring-kube-prometheus-prometheus 9091:9090

# Query metrics via API
curl "http://localhost:9091/api/v1/query?query=bms_feeder_zone_temperature_celsius"

# Check Prometheus targets
start http://localhost:9091/targets
```

### Grafana Access

```powershell
# Port forward Grafana
kubectl port-forward -n monitoring svc/monitoring-grafana 3001:80

# Get admin password
kubectl get secret -n monitoring monitoring-grafana -o jsonpath="{.data.admin-password}" | ForEach-Object { [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String($_)) }

# Restart Grafana
kubectl rollout restart deployment -n monitoring monitoring-grafana
```

---

## 🎉 Success Checklist

Your BMS integration is complete when:

- ✅ BMS pod status: `Running` (1/1 READY)
- ✅ BMS logs show zone updates every 30 seconds
- ✅ Prometheus targets show BMS as `UP` (1/1 up)
- ✅ Prometheus query returns 5 series for `bms_feeder_zone_temperature_celsius`
- ✅ Grafana dashboard displays live HVAC zone data
- ✅ Dashboard panels update every 5 seconds
- ✅ Values in dashboard match BMS pod logs

---

## 📚 Additional Resources

- **BMS Data Feeder Documentation**: `pkg/sustainability_signals/quickstart_bms.md`
- **Kubernetes Manifests**: `deploy/k8s/k8s-greenscale.yaml`
- **ServiceMonitor Configuration**: `deploy/monitoring/servicemonitors.yaml`
- **Grafana Dashboard JSON**: `monitoring/grafana-dashboard.json`
- **Docker Compose Setup**: `monitoring/docker-compose.yml`

---

**Last Updated:** November 11, 2025  
**Version:** 1.0.0  
**Maintainer:** GreenScale Team
