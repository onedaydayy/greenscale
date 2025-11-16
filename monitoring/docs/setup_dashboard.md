# GreenScale Grafana Dashboard Setup Guide

This guide provides a comprehensive step-by-step process for setting up and running the GreenScale Energy Management Grafana Dashboard.

---

## System Architecture

Before starting, understand how the GreenScale components interact:

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         Kubernetes Cluster                              │
│                                                                         │
│  ┌──────────────────────────────────────────────────────────────────┐ │
│  │                    Monitoring Namespace                          │ │
│  │                                                                  │ │
│  │  ┌──────────────┐      ┌──────────────┐      ┌──────────────┐  │ │
│  │  │  Prometheus  │◄─────┤   Grafana    │      │  Alertmanager│  │ │
│  │  │   (Metrics   │      │  (Dashboard) │      │              │  │ │
│  │  │   Storage)   │      │              │      │              │  │ │
│  │  └──────┬───────┘      └──────────────┘      └──────────────┘  │ │
│  │         │ Scrapes                                               │ │
│  └─────────┼───────────────────────────────────────────────────────┘ │
│            │                                                          │
│  ┌─────────▼──────────────────────────────────────────────────────┐ │
│  │                    GreenScale Namespace                         │ │
│  │                                                                 │ │
│  │  ┌────────────────┐    ┌────────────────┐   ┌───────────────┐ │ │
│  │  │  GreenScale    │    │   BMS Feeder   │   │ Consolidation │ │ │
│  │  │   Exporter     │───▶│  (HVAC Zones)  │   │    Engine     │ │ │
│  │  │ (Node Metrics) │    │                │   │               │ │ │
│  │  └────────────────┘    └────────────────┘   └───────┬───────┘ │ │
│  │                                                      │         │ │
│  │  ┌────────────────┐    ┌────────────────┐          │         │ │
│  │  │  Predictive    │    │     Power      │          │         │ │
│  │  │    Scaling     │◄───┤  Management    │◄─────────┘         │ │
│  │  │    Engine      │    │    Service     │                    │ │
│  │  └────────┬───────┘    └────────────────┘                    │ │
│  │           │                                                   │ │
│  │  ┌────────▼───────┐                                          │ │
│  │  │    Decision    │                                          │ │
│  │  │     Engine     │                                          │ │
│  │  │ (Orchestrator) │                                          │ │
│  │  └────────────────┘                                          │ │
│  │                                                               │ │
│  │  All services expose /metrics endpoint for Prometheus        │ │
│  └───────────────────────────────────────────────────────────────┘ │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

**Data Flow:**
1. **GreenScale Exporter** → Generates simulated node metrics
2. **BMS Feeder** → Provides HVAC zone temperature and energy data
3. **Consolidation Engine** → Performs workload consolidation and tracks metrics
4. **Predictive Scaling Engine** → ML-based predictions for resource scaling
5. **Power Management Service** → Controls node power states
6. **Decision Engine** → Orchestrates scaling decisions
7. **Prometheus** → Scrapes metrics from all services every 15 seconds
8. **Grafana** → Visualizes metrics from Prometheus

---

## Prerequisites

Ensure you have the following installed:

- ✅ **Kubernetes cluster** (kind, minikube, or production)
- ✅ **kubectl** (v1.20+)
- ✅ **Docker** (v20.10+)
- ✅ **Helm** (v3.0+)
- ✅ **Git** (for cloning the repository)

---

## Step 1: Verify Kubernetes Cluster

**Purpose:** Ensure your Kubernetes cluster is running and accessible.

```bash
# Check cluster connection
kubectl cluster-info

# List all nodes (should show at least 1 node in Ready state)
kubectl get nodes

# For kind clusters, verify cluster exists
kind get clusters
```

**Expected Output:**
```
Kubernetes control plane is running at https://...
CoreDNS is running at https://...

NAME                 STATUS   ROLES           AGE   VERSION
kind-control-plane   Ready    control-plane   10m   v1.27.0
```

**✅ Checkpoint:** Cluster is running with nodes in `Ready` state.

---

## Step 2: Deploy Prometheus Monitoring Stack

**Purpose:** Prometheus collects and stores metrics from all GreenScale services.

### 2.1 Add Prometheus Helm Repository

```bash
# Add the Prometheus community Helm repository
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts

# Update Helm repositories
helm repo update
```

### 2.2 Install Prometheus Stack

```bash
# Install Prometheus, Grafana, and Alertmanager
helm install monitoring prometheus-community/kube-prometheus-stack \
  --namespace monitoring \
  --create-namespace \
  --set prometheus.prometheusSpec.serviceMonitorSelectorNilUsesHelmValues=false \
  --set prometheus.prometheusSpec.retention=7d \
  --set prometheus.prometheusSpec.scrapeInterval=15s
```

### 2.3 Verify Prometheus Deployment

```bash
# Check all pods in monitoring namespace
kubectl get pods -n monitoring

# Wait for all pods to be Running (this may take 2-3 minutes)
kubectl wait --for=condition=Ready pods --all -n monitoring --timeout=300s
```

**Expected Output:**
```
NAME                                                   READY   STATUS    RESTARTS   AGE
monitoring-grafana-xxxxxxxxx-xxxxx                     3/3     Running   0          2m
monitoring-kube-prometheus-operator-xxxxxxxxx-xxxxx    1/1     Running   0          2m
monitoring-kube-prometheus-prometheus-0                2/2     Running   0          2m
monitoring-kube-state-metrics-xxxxxxxxx-xxxxx          1/1     Running   0          2m
monitoring-prometheus-node-exporter-xxxxx              1/1     Running   0          2m
```

**✅ Checkpoint:** All Prometheus pods are in `Running` state.

---

## Step 3: Deploy GreenScale Services (In Order)

**Purpose:** Deploy each GreenScale microservice in the correct dependency order.

### 3.1 Create GreenScale Namespace

```bash
# Create the greenscale namespace
kubectl create namespace greenscale

# Verify namespace creation
kubectl get namespace greenscale
```

### 3.2 Deploy GreenScale Exporter (Foundation Service)

**Purpose:** Provides simulated node metrics (CPU, memory, power consumption).

```bash
# Navigate to GreenScale root directory
cd /path/to/GreenScale

# Build Docker image
docker build -t greenscale/exporter:latest -f pkg/greenscale_exporter/Dockerfile .

# Load image into kind cluster (if using kind)
kind load docker-image greenscale/exporter:latest --name <cluster-name>

# Deploy the exporter
kubectl apply -f deploy/k8s/k8s-greenscale.yaml

# Verify exporter is running
kubectl get pods -n greenscale -l app=greenscale-exporter
kubectl wait --for=condition=Ready pod -l app=greenscale-exporter -n greenscale --timeout=120s
```

**Expected Output:**
```
NAME                                  READY   STATUS    RESTARTS   AGE
greenscale-exporter-xxxxxxxxx-xxxxx   1/1     Running   0          30s
```

**✅ Checkpoint:** GreenScale Exporter is running and exposing metrics on port 8000.

### 3.3 Deploy BMS Feeder (HVAC Data Service)

**Purpose:** Provides HVAC zone temperature and energy consumption data.

```bash
# Build Docker image
docker build -t greenscale/bms-feeder:latest -f pkg/bms_feeder/Dockerfile .

# Load image into kind cluster (if using kind)
kind load docker-image greenscale/bms-feeder:latest --name <cluster-name>

# Verify BMS Feeder is running
kubectl get pods -n greenscale -l app=bms-feeder
kubectl wait --for=condition=Ready pod -l app=bms-feeder -n greenscale --timeout=120s
```

**Expected Output:**
```
NAME                          READY   STATUS    RESTARTS   AGE
bms-feeder-xxxxxxxxx-xxxxx    1/1     Running   0          30s
```

**✅ Checkpoint:** BMS Feeder is running and exposing metrics on port 8001.

### 3.4 Deploy Power Management Service

**Purpose:** Controls node power states (ON, OFF, STANDBY).

```bash
# Build Docker image
docker build -t greenscale/power-management:latest -f pkg/power_management_service/Dockerfile .

# Load image into kind cluster (if using kind)
kind load docker-image greenscale/power-management:latest --name <cluster-name>

# Verify Power Management Service is running
kubectl get pods -n greenscale -l app=power-management
kubectl wait --for=condition=Ready pod -l app=power-management -n greenscale --timeout=120s
```

**Expected Output:**
```
NAME                                  READY   STATUS    RESTARTS   AGE
power-management-xxxxxxxxx-xxxxx      1/1     Running   0          30s
```

**✅ Checkpoint:** Power Management Service is running on port 50052.

### 3.5 Deploy Predictive Scaling Engine (ML Service)

**Purpose:** Provides ML-based predictions for resource scaling.

```bash
# Build Docker image
docker build -t greenscale/predictive-scaling:latest -f pkg/predictive_scaling_engine/Dockerfile .

# Load image into kind cluster (if using kind)
kind load docker-image greenscale/predictive-scaling:latest --name <cluster-name>

# Verify Predictive Scaling Engine is running
kubectl get pods -n greenscale -l app=predictive-scaling
kubectl wait --for=condition=Ready pod -l app=predictive-scaling -n greenscale --timeout=120s
```

**Expected Output:**
```
NAME                                    READY   STATUS    RESTARTS   AGE
predictive-scaling-xxxxxxxxx-xxxxx      1/1     Running   0          30s
```

**✅ Checkpoint:** Predictive Scaling Engine is running and exposing metrics on port 8003.

### 3.6 Deploy Consolidation Engine

**Purpose:** Performs workload consolidation to save energy.

```bash
# Build Docker image
docker build -t greenscale/consolidation-engine:v11 -f pkg/consolidation_engine/Dockerfile .

# Load image into kind cluster (if using kind)
kind load docker-image greenscale/consolidation-engine:v11 --name <cluster-name>

# Verify Consolidation Engine is running
kubectl get pods -n greenscale -l app=consolidation-engine
kubectl wait --for=condition=Ready pod -l app=consolidation-engine -n greenscale --timeout=120s

# IMPORTANT: Scale to exactly 1 replica to avoid duplicate metrics
kubectl scale deployment consolidation-engine --replicas=1 -n greenscale
```

**Expected Output:**
```
NAME                                    READY   STATUS    RESTARTS   AGE
consolidation-engine-xxxxxxxxx-xxxxx    1/1     Running   0          30s
```

**✅ Checkpoint:** Consolidation Engine is running with exactly 1 replica.

### 3.7 Deploy Decision Engine (Orchestrator)

**Purpose:** Orchestrates scaling decisions based on all inputs.

```bash
# Build Docker image
docker build -t greenscale/decision-engine:latest -f pkg/decision_engine/Dockerfile .

# Load image into kind cluster (if using kind)
kind load docker-image greenscale/decision-engine:latest --name <cluster-name>

# Verify Decision Engine is running
kubectl get pods -n greenscale -l app=decision-engine
kubectl wait --for=condition=Ready pod -l app=decision-engine -n greenscale --timeout=120s
```

**Expected Output:**
```
NAME                               READY   STATUS    RESTARTS   AGE
decision-engine-xxxxxxxxx-xxxxx    1/1     Running   0          30s
```

**✅ Checkpoint:** Decision Engine is running on port 50053.

### 3.8 Verify All GreenScale Services

```bash
# Check all pods in greenscale namespace
kubectl get pods -n greenscale

# Check all services
kubectl get svc -n greenscale
```

**Expected Output:**
```
NAME                                    READY   STATUS    RESTARTS   AGE
greenscale-exporter-xxxxxxxxx-xxxxx     1/1     Running   0          5m
bms-feeder-xxxxxxxxx-xxxxx              1/1     Running   0          4m
power-management-xxxxxxxxx-xxxxx        1/1     Running   0          3m
predictive-scaling-xxxxxxxxx-xxxxx      1/1     Running   0          2m
consolidation-engine-xxxxxxxxx-xxxxx    1/1     Running   0          1m
decision-engine-xxxxxxxxx-xxxxx         1/1     Running   0          30s
```

**✅ Checkpoint:** All 6 GreenScale services are running.

---

## Step 4: Verify Prometheus is Scraping Metrics

**Purpose:** Ensure Prometheus is collecting metrics from all services.

### 4.1 Port-Forward to Prometheus

```bash
# Forward Prometheus to localhost:9091
kubectl port-forward -n monitoring svc/monitoring-kube-prometheus-prometheus 9091:9090
```

### 4.2 Check Prometheus Targets

1. Open browser to **http://localhost:9091**
2. Navigate to **Status** → **Targets**
3. Verify all GreenScale services are listed and **UP**

### 4.3 Test Metric Queries

In the Prometheus UI, run these test queries:

```promql
# Test GreenScale Exporter metrics
greenscale_node_power_consumption_watts

# Test BMS Feeder metrics
bms_feeder_zone_temperature_celsius

# Test Consolidation Engine metrics
consolidation_engine_consolidations_total

# Test Predictive Scaling metrics
predictive_scaling_model_accuracy

# Test Power Management metrics
greenscale_node_power_state
```

**Expected Output:** Each query should return time series data with timestamps.

**✅ Checkpoint:** Prometheus is successfully scraping metrics from all services.

---

## Step 3: Access Grafana Dashboard

### 3.1 Port-Forward Grafana Service

```bash
# Port-forward Grafana to localhost:3001
kubectl port-forward -n monitoring svc/monitoring-grafana 3001:80
```

### 3.2 Login to Grafana

1. Open browser to **http://localhost:3001**
2. Login with default credentials:
   - **Username:** `admin`
   - **Password:** (or check with `kubectl get secret -n monitoring monitoring-grafana -o jsonpath="{.data.admin-password}" | base64 --decode`)

### 3.3 Import GreenScale Dashboard

**Option A: Import via UI**
1. Click **Dashboards** → **Import**
2. Click **Upload JSON file**
3. Select `monitoring/grafana-dashboard.json`
4. Select **Prometheus** as the data source
5. Click **Import**

**Option B: Import via kubectl**
```bash
# Create ConfigMap with dashboard JSON
kubectl create configmap greenscale-dashboard \
  --from-file=monitoring/grafana-dashboard.json \
  -n monitoring

# Restart Grafana to load dashboard
kubectl rollout restart deployment/monitoring-grafana -n monitoring
```

---

## Step 4: Verify Dashboard Panels

Once the dashboard loads, verify all panels are displaying data:

### ✅ HVAC Zone Monitoring
- **Zone Temperatures** - Should show temperature readings for each zone
- **Temperature Trends** - Time series of zone temperatures
- **HVAC Energy Consumption** - Energy usage per zone

### ✅ Power Management Nodes
- **Node Power Status** - Table showing node states (ON/OFF/STANDBY)
- **Node Power Consumption** - Power usage trends
- **Resource Utilization** - CPU and memory usage

### ✅ Environmental Impact
- **Carbon Intensity** - Current grid carbon intensity
- **Total Energy Consumption** - Cluster-wide energy usage
- **Total Energy Saved** - Energy saved from consolidations
- **Power Distribution by Zone** - Pie chart of zone power usage

### ✅ Consolidation Engine
- **Total Consolidations (Last Hour)** - Recent consolidation count
- **Energy Saved (Last Hour)** - Recent energy savings
- **Consolidation Mode** - Normal vs Aggressive mode
- **Recommended Node Count** - Optimal node count from predictive engine
- **Consolidation Activity (Cumulative)** - Time series showing:
  - Pods Migrated (80% of total)
  - Pods Evicted (20% of total)
  - Nodes Cordoned
  - Nodes Powered Down
- **Node Availability by Utilization** - Pie chart of node utilization categories
- **Cluster Utilization** - CPU and memory usage ratios

### ✅ Predictive Scaling Engine
- **ML Model Accuracy (R²)** - Model performance metric
- **Predicted Resource Usage** - CPU and memory predictions
- **Cost Breakdown (Normalized)** - Energy, thermal, carbon, and wakeup costs

---

## Troubleshooting

### Issue: Panels Show "No Data"

**Cause:** Services not running or metrics not being scraped.

**Solution:**
```bash
# Check if all pods are running
kubectl get pods -n greenscale
kubectl get pods -n monitoring

# Check pod logs for errors
kubectl logs -n greenscale <pod-name>

# Verify Prometheus is scraping metrics
kubectl port-forward -n monitoring svc/monitoring-kube-prometheus-prometheus 9090:9090
# Visit http://localhost:9090/targets to see scrape status
```

### Issue: Duplicate Datapoints in Charts

**Cause:** Multiple replicas of the same service running.

**Solution:**
```bash
# Scale consolidation engine to 1 replica
kubectl scale deployment consolidation-engine --replicas=1 -n greenscale

# Verify only 1 pod is running
kubectl get pods -n greenscale -l app=consolidation-engine
```

### Issue: "ImagePullBackOff" Errors

**Cause:** Docker images not loaded into kind cluster.

**Solution:**
```bash
# Build and load images into kind
docker build -t greenscale/consolidation-engine:v11 -f pkg/consolidation_engine/Dockerfile .
kind load docker-image greenscale/consolidation-engine:v11 --name <cluster-name>

# Restart deployment
kubectl rollout restart deployment/consolidation-engine -n greenscale
```

### Issue: Grafana Shows "Data source not found"

**Cause:** Prometheus data source not configured.

**Solution:**
1. Go to **Configuration** → **Data Sources**
2. Add **Prometheus** data source
3. Set URL to: `http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090`
4. Click **Save & Test**

### Issue: Metrics Show 0 or Incorrect Values

**Cause:** Services in demo mode or not receiving real data.

**Solution:**
```bash
# Check consolidation engine logs
kubectl logs -n greenscale -l app=consolidation-engine --tail=50

# Look for "[DEMO MODE]" messages - this is expected if nodes don't exist
# The system will simulate consolidations and increment metrics
```

---

## Dashboard Refresh and Time Range

- **Auto-refresh:** Dashboard refreshes every **10 seconds** by default
- **Time range:** Default is **Last 5 minutes**
- To change: Use the time picker in the top-right corner

---

## Service Health Checklist

Before running the dashboard, ensure:

- [ ] Kubernetes cluster is running
- [ ] Prometheus is deployed and scraping metrics
- [ ] All GreenScale services are deployed in `greenscale` namespace
- [ ] All pods are in `Running` state (check with `kubectl get pods -n greenscale`)
- [ ] Grafana is accessible at `http://localhost:3001`
- [ ] Prometheus data source is configured in Grafana
- [ ] Dashboard JSON is imported successfully

---

## Quick Start Commands

```bash
# 1. Verify cluster
kubectl cluster-info

# 2. Check all services
kubectl get pods -n greenscale
kubectl get pods -n monitoring

# 3. Port-forward Grafana
kubectl port-forward -n monitoring svc/monitoring-grafana 3001:80

# 4. Open browser
# http://localhost:3001
# Login: admin / prom-operator

# 5. Import dashboard
# Dashboards → Import → Upload monitoring/grafana-dashboard.json
```

---

## Additional Resources

- **Prometheus Queries:** See `monitoring/docs/prometheus_queries.md`
- **Metric Definitions:** See `monitoring/docs/metrics.md`
- **Architecture Overview:** See `docs/architecture.md`

---

## Support

If you encounter issues:
1. Check the **Troubleshooting** section above
2. Review pod logs: `kubectl logs -n greenscale <pod-name>`
3. Verify Prometheus targets: http://localhost:9090/targets
4. Check Grafana data source configuration
