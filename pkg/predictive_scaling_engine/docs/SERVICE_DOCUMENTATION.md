# Predictive Scaling Engine - Technical Service Documentation

## Service Overview

**Service Name:** Predictive Scaling Engine
**Type:** gRPC Service + Machine Learning Prediction Service
**Language:** Python 3.11+
**Framework:** gRPC (Protocol Buffers), XGBoost ML
**Ports:**
- 50054 (gRPC)
- 9000 (Prometheus Metrics)
**Namespace:** `greenscale`

### Purpose

The Predictive Scaling Engine provides machine learning-powered workload forecasting to enable proactive scaling decisions. It predicts future CPU and memory utilization 5-15 minutes ahead using historical data, environmental signals (carbon intensity, HVAC temperature), and multi-cost optimization to recommend scaling actions (scale_up, scale_down, maintain) that minimize energy consumption and environmental impact.

### Core Responsibilities

1. **ML Model Training**: Train XGBoost regression models using 7 days of historical Prometheus data
2. **Real-Time Prediction**: Forecast CPU/memory usage 5-15 minutes ahead using current cluster state
3. **Multi-Source Data Collection**: Aggregate metrics from Kubernetes API, sustainability_signals gRPC, etcd, and Prometheus
4. **Cost Optimization**: Calculate multi-factor cost (energy, thermal, carbon, boot) for scaling recommendations
5. **Scaling Recommendations**: Provide actionable decisions (scale_up, scale_down, maintain) with confidence scores
6. **Integration with Consolidation Engine**: Supply ML predictions to guide consolidation decisions
7. **Metrics Export**: Expose comprehensive Prometheus metrics for model accuracy, latency, and predictions

---

## System Architecture

### Service Position in GreenScale

```
┌──────────────────────────────────────────────────────────────────────┐
│                       GreenScale Platform                            │
├──────────────────────────────────────────────────────────────────────┤
│                                                                      │
│  ┌──────────────────────┐       ┌────────────────────────────────┐ │
│  │ Consolidation Engine │ ────▶ │ Predictive Scaling Engine      │ │
│  │   Port: 50052        │ gRPC  │   (this service)               │ │
│  └──────────────────────┘       │   Port: 50054                  │ │
│                                 └──────────┬─────────────────────┘ │
│                                            │                        │
│                                            │ Queries:               │
│                                            │ - K8s Metrics API      │
│                                            │ - sustainability_signals│
│                                            │ - etcd (HVAC zones)    │
│                                            │ - Prometheus (fallback)│
│                                            ▼                        │
│  ┌──────────────────────┐       ┌───────────────────────────────┐ │
│  │  Kubernetes          │       │  Sustainability Signals       │ │
│  │  Metrics API         │       │  Port: 50053 (gRPC)           │ │
│  └──────────────────────┘       └───────────────────────────────┘ │
│           ▲                                    ▲                   │
│           │                                    │                   │
│  ┌────────┴────────┐              ┌───────────┴────────────────┐  │
│  │  etcd (HVAC)    │              │  Prometheus (Historical)   │  │
│  │  Port: 2379     │              │  Port: 9090                │  │
│  └─────────────────┘              └────────────────────────────┘  │
└──────────────────────────────────────────────────────────────────────┘
```

### Communication Patterns

| Direction | Protocol | Endpoint | Purpose |
|-----------|----------|----------|---------|
| **Inbound** | gRPC | `:50054` | Receive prediction requests from Consolidation Engine |
| **Inbound** | HTTP | `:9000/metrics` | Prometheus metrics scrape |
| **Outbound** | Kubernetes Metrics API | In-cluster service account | Real-time CPU/memory usage (10-min window) |
| **Outbound** | gRPC | `sustainability-signals.greenscale.svc.cluster.local:50053` | Carbon intensity (gCO2/kWh) |
| **Outbound** | etcd v3 | `etcd.datastore.svc.cluster.local:2379` | HVAC zone temperature data |
| **Outbound** | HTTP | `monitoring-kube-prometheus-prometheus.monitoring.svc:9090` | Historical metrics for training, fallback for inference |

---

## Data Flow

### Training Flow (Historical Data)

```
┌─────────────────────────────────────────────────────────────────────┐
│ 1. Data Collection (7 Days Historical)                              │
│    Prometheus Query: 7d worth of metrics                            │
└─────────────────────────────────────────────────────────────────────┘
           │
           │ PromQL: node_cpu_seconds_total, node_memory_MemAvailable_bytes,
           │         greenscale_carbon_intensity, bms_zone_temperature
           ▼
┌─────────────────────────────────────────────────────────────────────┐
│ 2. Feature Engineering                                               │
│    - Time features: hour (0-23), day_of_week (0-6)                  │
│    - Lag features: CPU/MEM at t-1min, t-2min, t-5min, t-10min       │
│    - Rolling stats: 5min rolling mean/std for CPU/memory            │
│    - Trends: diff from t-1, diff from t-5                           │
│    - Environmental: carbon_intensity (gCO2/kWh), hvac_temp (°C)     │
│    Total: 22 engineered features                                    │
└─────────────────────────────────────────────────────────────────────┘
           │
           │ Feature matrix: (samples, 22 features)
           ▼
┌─────────────────────────────────────────────────────────────────────┐
│ 3. Model Training (XGBoost)                                          │
│    - Algorithm: XGBoost Regressor (single model, no ensemble)       │
│    - Targets: CPU usage, Memory usage (separate models)             │
│    - Train/Test Split: 80/20                                        │
│    - Hyperparameters: max_depth=6, n_estimators=100                 │
│    - Evaluation: R² score (typical: 0.85-0.95)                      │
└─────────────────────────────────────────────────────────────────────┘
           │
           │ Trained models + metadata
           ▼
┌─────────────────────────────────────────────────────────────────────┐
│ 4. Model Persistence                                                 │
│    - Save to: /models/model.pkl                                     │
│    - Metadata: version (timestamp), accuracy (R²), feature_names    │
│    - Size: ~1-3 MB                                                  │
└─────────────────────────────────────────────────────────────────────┘
```

### Inference Flow (Real-Time Prediction)

```
┌─────────────────────────────────────────────────────────────────────┐
│ 1. Client Request (Consolidation Engine)                            │
│    gRPC: PredictScaling(current_metrics, environmental_signals)     │
└─────────────────────────────────────────────────────────────────────┘
           │
           │ PredictionRequest { timestamp, current_metrics, env_signals }
           ▼
┌─────────────────────────────────────────────────────────────────────┐
│ 2. Multi-Source Data Collection (Real-Time)                         │
│                                                                      │
│    ┌─────────────────────────────────────────────────────────────┐ │
│    │ 2a. Kubernetes Metrics API (Primary)                        │ │
│    │     Query: Last 10 minutes of CPU/memory usage              │ │
│    │     Returns: Time-series data for lag feature extraction    │ │
│    │     Fallback: If unavailable, use Prometheus                │ │
│    └─────────────────────────────────────────────────────────────┘ │
│                                                                      │
│    ┌─────────────────────────────────────────────────────────────┐ │
│    │ 2b. Sustainability Signals gRPC (Primary)                   │ │
│    │     Call: GetCarbonIntensity(location)                      │ │
│    │     Returns: grams_co2_per_kwh (e.g., 385.0)                │ │
│    │     Fallback: Use default 400 gCO2/kWh                      │ │
│    └─────────────────────────────────────────────────────────────┘ │
│                                                                      │
│    ┌─────────────────────────────────────────────────────────────┐ │
│    │ 2c. etcd (Primary for HVAC)                                 │ │
│    │     Path: /greenscale/hvac_zones/{zone}                     │ │
│    │     Returns: temperature_c (e.g., 23.0)                     │ │
│    │     Fallback: Use default 25°C                              │ │
│    └─────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────┘
           │
           │ Collected: current metrics, lag features, environmental data
           ▼
┌─────────────────────────────────────────────────────────────────────┐
│ 3. Feature Extraction (from collected data)                         │
│    - Extract real lag values from 10-min window (NOT hardcoded)     │
│    - Calculate rolling statistics from time series                  │
│    - Include environmental features: carbon_intensity, hvac_temp    │
│    - Create feature vector: (1, 22) matching training format        │
└─────────────────────────────────────────────────────────────────────┘
           │
           │ Feature vector: [hour, day_of_week, cpu_lag_1, ..., carbon, temp]
           ▼
┌─────────────────────────────────────────────────────────────────────┐
│ 4. ML Prediction (XGBoost Inference)                                │
│    - Load model from /models/model.pkl                              │
│    - Predict CPU usage (0-1 range)                                  │
│    - Predict memory usage (0-1 range)                               │
│    - Inference latency: ~100ms                                      │
│    - No heuristic overrides (trusts ML predictions)                 │
└─────────────────────────────────────────────────────────────────────┘
           │
           │ predicted_cpu_usage, predicted_memory_usage
           ▼
┌─────────────────────────────────────────────────────────────────────┐
│ 5. Multi-Cost Optimization                                           │
│    - Energy Cost: CPU/memory power consumption                      │
│    - Thermal Cost: HVAC temperature penalties                       │
│    - Carbon Cost: Grid carbon intensity                             │
│    - Boot Cost: Node wake-up overhead                               │
│    - Calculate total cost for scale_up/down/maintain decisions      │
└─────────────────────────────────────────────────────────────────────┘
           │
           │ total_cost, cost_breakdown
           ▼
┌─────────────────────────────────────────────────────────────────────┐
│ 6. Scaling Decision Logic                                            │
│    - Threshold-based decision:                                       │
│      * Scale Up:   predicted_cpu > 85% (MAX_UTIL_THRESHOLD)         │
│      * Scale Down: predicted_cpu < 30% (MIN_UTIL_THRESHOLD)         │
│      * Maintain:   30% ≤ predicted_cpu ≤ 85%                        │
│    - Calculate confidence score (distance from thresholds)          │
│    - Determine recommended_nodes (scale_up: +1, scale_down: -1)     │
└─────────────────────────────────────────────────────────────────────┘
           │
           │ action, recommended_nodes, confidence
           ▼
┌─────────────────────────────────────────────────────────────────────┐
│ 7. Response Formatting                                               │
│    PredictionResponse {                                              │
│      action: "scale_up" | "scale_down" | "maintain"                 │
│      predicted_cpu_usage: 0.873                                      │
│      predicted_memory_usage: 0.801                                   │
│      recommended_nodes: 3                                            │
│      confidence: 0.877                                               │
│      cost_breakdown: {energy: 0.456, thermal: 0.123, ...}            │
│    }                                                                 │
└─────────────────────────────────────────────────────────────────────┘
           │
           │ gRPC response
           ▼
┌─────────────────────────────────────────────────────────────────────┐
│ 8. Metrics Update                                                    │
│    - Update Prometheus metrics:                                     │
│      * predictive_scaling_predictions_total++                       │
│      * predictive_scaling_predicted_cpu_usage = 0.873               │
│      * predictive_scaling_recommendation = "scale_up"               │
│      * predictive_scaling_rpc_latency_seconds (histogram)           │
└─────────────────────────────────────────────────────────────────────┘
```

---

## API Specifications

### gRPC Service Definition

**File:** `predictive_scaling.proto`

```protobuf
service PredictiveService {
  rpc PredictScaling(PredictionRequest) returns (PredictionResponse);
  rpc GetModelHealth(Empty) returns (ModelHealthResponse);
}

message PredictionRequest {
  string timestamp = 1;
  map<string, double> current_metrics = 2;  // cpu_current, mem_current, current_nodes
  map<string, double> environmental_signals = 3;  // carbon_intensity, temperature
}

message PredictionResponse {
  double predicted_cpu_usage = 1;       // Range: 0.0-1.0
  double predicted_memory_usage = 2;    // Range: 0.0-1.0
  int32 recommended_nodes = 3;          // e.g., 3 nodes
  string action = 4;                    // "scale_up", "scale_down", "maintain"
  double confidence = 5;                // Range: 0.0-1.0
  map<string, double> cost_breakdown = 6;  // energy, thermal, carbon, wakeup, total
}

message ModelHealthResponse {
  string model_version = 1;             // e.g., "20251110_192345"
  double current_accuracy = 2;          // R² score (0.85-0.95 typical)
  string last_trained = 3;              // ISO timestamp or "unknown"
  int64 predictions_served = 4;         // Total predictions since start
  double avg_latency_ms = 5;            // Average inference latency
}
```

### Request/Response Examples

#### Example 1: High Load Scenario (Scale Up)

**Request:**
```json
{
  "timestamp": "2025-11-18T14:30:00Z",
  "current_metrics": {
    "cpu_current": 0.85,
    "mem_current": 0.78,
    "current_nodes": 2
  },
  "environmental_signals": {
    "carbon_intensity": 200.0,
    "temperature": 23.0
  }
}
```

**Response:**
```json
{
  "predicted_cpu_usage": 0.873,
  "predicted_memory_usage": 0.801,
  "recommended_nodes": 3,
  "action": "scale_up",
  "confidence": 0.877,
  "cost_breakdown": {
    "energy": 0.456,
    "thermal": 0.123,
    "carbon": 0.089,
    "wakeup": 0.200,
    "total": 0.868
  }
}
```

#### Example 2: Low Load Scenario (Scale Down)

**Request:**
```json
{
  "timestamp": "2025-11-18T03:00:00Z",
  "current_metrics": {
    "cpu_current": 0.18,
    "mem_current": 0.22,
    "current_nodes": 3
  },
  "environmental_signals": {
    "carbon_intensity": 480.0,
    "temperature": 26.0
  }
}
```

**Response:**
```json
{
  "predicted_cpu_usage": 0.151,
  "predicted_memory_usage": 0.201,
  "recommended_nodes": 1,
  "action": "scale_down",
  "confidence": 0.923,
  "cost_breakdown": {
    "energy": 0.234,
    "thermal": 0.298,
    "carbon": 0.412,
    "wakeup": 0.000,
    "total": 0.944
  }
}
```

#### Example 3: Model Health Check

**Request:** (Empty)

**Response:**
```json
{
  "model_version": "20251110_192345",
  "current_accuracy": 0.877,
  "last_trained": "2025-11-10T19:23:45Z",
  "predictions_served": 1542,
  "avg_latency_ms": 0.103
}
```

---

## Environment Variables

### Service Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `GRPC_PORT` | `50054` | gRPC server port |
| `METRICS_PORT` | `9000` | Prometheus metrics port |
| `MODEL_PATH` | `/models/model.pkl` | Path to trained XGBoost model file |

### Data Source Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `PROMETHEUS_URL` | `http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090` | Prometheus API URL for training |
| `SUSTAINABILITY_SIGNALS_ADDR` | `sustainability-signals.greenscale.svc.cluster.local:50053` | gRPC endpoint for carbon intensity |
| `ETCD_HOST` | `etcd.datastore.svc.cluster.local` | etcd hostname for HVAC zone data |
| `ETCD_PORT` | `2379` | etcd port |
| `DEFAULT_HVAC_ZONE` | `z0` | Default HVAC zone if not specified |

### ML Model Parameters

| Variable | Default | Description |
|----------|---------|-------------|
| `TRAINING_DAYS` | `7` | Days of historical data for training |
| `PREDICTION_LOOKFORWARD_MINUTES` | `15` | Forecast horizon in minutes |
| `MAX_UTIL_THRESHOLD` | `0.85` | CPU threshold for scale_up (85%) |
| `MIN_UTIL_THRESHOLD` | `0.30` | CPU threshold for scale_down (30%) |

### Feature Engineering

| Variable | Default | Description |
|----------|---------|-------------|
| `LAG_MINUTES` | `1,2,5,10` | Lag feature time offsets (comma-separated) |
| `ROLLING_WINDOW_MINUTES` | `5` | Window size for rolling statistics |

### Fallback Values (when services unavailable)

| Variable | Default | Description |
|----------|---------|-------------|
| `DEFAULT_CARBON_INTENSITY` | `400.0` | Default carbon intensity (gCO2/kWh) |
| `DEFAULT_TEMPERATURE` | `25.0` | Default HVAC temperature (°C) |

---

## Prometheus Metrics

**Metrics Endpoint:** `http://localhost:9000/metrics`

### Model Performance Metrics

| Metric | Type | Description | Example Value |
|--------|------|-------------|---------------|
| `predictive_scaling_model_accuracy` | Gauge | Model R² score (0-1) | 0.877 |
| `predictive_scaling_model_loaded` | Gauge | Whether model is loaded (0 or 1) | 1.0 |

### Prediction Metrics

| Metric | Type | Description | Example Value |
|--------|------|-------------|---------------|
| `predictive_scaling_predictions_total` | Counter | Total predictions served | 1542 |
| `predictive_scaling_predicted_cpu_usage` | Gauge | Last predicted CPU (0-1) | 0.873 |
| `predictive_scaling_predicted_memory_usage` | Gauge | Last predicted memory (0-1) | 0.801 |
| `predictive_scaling_prediction_confidence` | Gauge | Last prediction confidence (0-1) | 0.877 |
| `predictive_scaling_recommended_nodes` | Gauge | Last recommended node count | 3 |

### Cost Metrics

| Metric | Type | Description | Example Value |
|--------|------|-------------|---------------|
| `predictive_scaling_cost_energy` | Gauge | Energy cost component (0-1) | 0.456 |
| `predictive_scaling_cost_thermal` | Gauge | Thermal cost component (0-1) | 0.123 |
| `predictive_scaling_cost_carbon` | Gauge | Carbon cost component (0-1) | 0.089 |
| `predictive_scaling_cost_wakeup` | Gauge | Wake-up cost component (0-1) | 0.200 |
| `predictive_scaling_cost_total` | Gauge | Total cost (0-1) | 0.868 |

### Performance Metrics

| Metric | Type | Description | Example Value |
|--------|------|-------------|---------------|
| `predictive_scaling_rpc_latency_seconds` | Histogram | gRPC call latency | P95: 0.5s |
| `predictive_scaling_inference_latency_seconds` | Histogram | ML inference latency | P95: 0.1s |
| `predictive_scaling_rpc_requests_total` | Counter | Total RPC requests | 1542 |
| `predictive_scaling_rpc_errors_total` | Counter | Total RPC errors | 0 |

### Health Metrics

| Metric | Type | Description | Example Value |
|--------|------|-------------|---------------|
| `predictive_scaling_service_health` | Gauge | Service health (1=healthy, 0=unhealthy) | 1.0 |
| `predictive_scaling_prometheus_available` | Gauge | Prometheus connectivity (1=yes, 0=no) | 1.0 |
| `predictive_scaling_k8s_api_available` | Gauge | K8s API connectivity (1=yes, 0=no) | 1.0 |

---

## Model Training

### Prerequisites

**Critical Requirements:**

1. **Prometheus with Persistent Storage**
   - Storage: 10Gi+ recommended
   - Retention: 15 days minimum
   - Required to maintain 7 days of historical metrics

   **Verify:**
   ```bash
   kubectl get pvc -n monitoring
   # Should show: prometheus-*-db-* with 10Gi

   kubectl get prometheus -n monitoring -o yaml | grep retention
   # Should show: retention: 15d
   ```

2. **Required Services Running**
   - `sustainability-signals` (for carbon intensity metrics)
   - `bms-data-feeder` (for HVAC temperature metrics)
   - `node-exporter` (for CPU/memory metrics)

3. **Required Prometheus Metrics (7+ days)**
   ```promql
   # Verify metrics exist
   node_cpu_seconds_total
   node_memory_MemAvailable_bytes
   greenscale_carbon_intensity_gco2_kwh
   bms_feeder_zone_temperature_celsius
   ```

### Training Process

**Step 1: Verify Data Availability**

```bash
# Check if 7 days of data exists
POD=$(kubectl get pods -n greenscale -l app=predictive-scaling-engine -o jsonpath='{.items[0].metadata.name}')

kubectl exec -n greenscale $POD -- python -c "
from data_collector import DataCollector
collector = DataCollector()
df = collector.collect_historical_data(days=7)
print(f'Collected {len(df)} samples over 7 days')
"
# Expected: Collected ~10000+ samples
```

**Step 2: Run Training**

```bash
# Run training inside cluster
kubectl exec -n greenscale $POD -- python train.py

# Expected output:
# Collecting historical data from Prometheus...
# Collected 10080 samples over 7 days
# Engineering features...
# Engineered features: (10055, 22)
# Training XGBoost models...
# XGBoost training complete
# CPU R² Score: 0.891
# Memory R² Score: 0.863
# Overall R² Score: 0.877
# Model saved to /models/model.pkl
```

**Step 3: Verify Model**

```bash
# Check model file exists
kubectl exec -n greenscale $POD -- ls -lh /models/model.pkl
# Expected: ~1-3 MB file

# Check model metadata
kubectl exec -n greenscale $POD -- python -c "
import pickle
with open('/models/model.pkl', 'rb') as f:
    model_data = pickle.load(f)
print(f'Model version: {model_data[\"metadata\"][\"version\"]}')
print(f'Accuracy: {model_data[\"metadata\"][\"accuracy\"]:.3f}')
print(f'Features: {len(model_data[\"metadata\"][\"feature_names\"])}')
"
# Expected: Version, Accuracy ~0.85-0.95, 22 features
```

**Step 4: Restart Service to Load New Model**

```bash
kubectl rollout restart deployment -n greenscale predictive-scaling-engine

# Wait for rollout
kubectl rollout status deployment -n greenscale predictive-scaling-engine

# Verify model loaded
kubectl logs -n greenscale -l app=predictive-scaling-engine --tail=20 | grep "Model loaded"
# Expected: ✅ Model loaded (version: YYYYMMDD_HHMMSS, accuracy: 0.877)
```

### Training Schedule

**Recommended:** Re-train weekly to adapt to changing workload patterns

```bash
# Create CronJob for weekly training
cat <<EOF | kubectl apply -f -
apiVersion: batch/v1
kind: CronJob
metadata:
  name: predictive-model-training
  namespace: greenscale
spec:
  schedule: "0 2 * * 0"  # Every Sunday at 2 AM
  jobTemplate:
    spec:
      template:
        spec:
          serviceAccountName: predictive-scaling-engine
          containers:
          - name: trainer
            image: greenscale/predictive-scaling-engine:latest
            command: ["python", "train.py"]
            volumeMounts:
            - name: model-storage
              mountPath: /models
          restartPolicy: OnFailure
          volumes:
          - name: model-storage
            persistentVolumeClaim:
              claimName: predictive-models-pvc
EOF
```

---

## Testing

### Unit Testing

**Run Test Suite:**

```bash
# Port-forward gRPC service
kubectl port-forward -n greenscale svc/predictive-scaling-engine 50054:50054 &

# Run comprehensive tests
python test_predictive.py

# Expected output:
# ==================================================================
#   🧪 Predictive Scaling Engine - Comprehensive Test Suite
# ==================================================================
# ✅ Connected successfully!
#
# Scenario 1: HIGH LOAD - Scale Up Expected
# 🎯 Recommendation: ⬆️  SCALE_UP
# ✅ Tests Completed: 7
# ❌ Tests Failed:    0
# ==================================================================
```

### Integration Testing

**Test with Consolidation Engine:**

```bash
cd pkg/consolidation_engine/test
python test_integration.py
```

### Load Testing

**Simulate High Request Rate:**

```bash
# Use ghz for gRPC load testing
ghz --insecure \
  --proto predictive_scaling.proto \
  --call predictive.PredictiveService/PredictScaling \
  -d '{
    "timestamp": "{{.Timestamp}}",
    "current_metrics": {"cpu_current": 0.65, "mem_current": 0.58, "current_nodes": 2},
    "environmental_signals": {"carbon_intensity": 280.0, "temperature": 22.0}
  }' \
  -n 1000 \
  -c 10 \
  localhost:50054

# Expected:
# Requests: 1000
# Duration: ~10-20s
# RPS: 50-100
# P95 latency: <500ms
```

---

## Troubleshooting

### Model Not Loading

**Symptoms:**
```
⚠️  Model file not found at /models/model.pkl
❌ Service health: CRITICAL (Model not loaded)
```

**Solutions:**

1. **Check if model file exists:**
   ```bash
   kubectl exec -n greenscale deploy/predictive-scaling-engine -- ls -lh /models/
   ```

2. **Generate model if missing:**
   ```bash
   POD=$(kubectl get pods -n greenscale -l app=predictive-scaling-engine -o jsonpath='{.items[0].metadata.name}')
   kubectl exec -n greenscale $POD -- python train_mock.py
   kubectl rollout restart deployment -n greenscale predictive-scaling-engine
   ```

### Prometheus Unavailable

**Symptoms:**
```
⚠️  Service health: DEGRADED (Prometheus unavailable)
predictive_scaling_prometheus_available 0
```

**Solutions:**

1. **Verify Prometheus is running:**
   ```bash
   kubectl get pods -n monitoring | grep prometheus
   ```

2. **Test connectivity:**
   ```bash
   kubectl exec -n greenscale deploy/predictive-scaling-engine -- \
     curl -s http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090/-/healthy
   ```

3. **Service continues with fallback logic** (uses K8s Metrics API instead)

### Insufficient Historical Data

**Symptoms:**
```
❌ Training failed: Insufficient data (collected 0 samples, need 10000+)
```

**Solutions:**

1. **Check Prometheus retention:**
   ```bash
   kubectl get prometheus -n monitoring -o yaml | grep retention
   # Should be 15d or more
   ```

2. **Wait for data collection** (7 days minimum)

3. **Use mock data for testing:**
   ```bash
   kubectl exec -n greenscale $POD -- python train_mock.py
   ```

### High RPC Error Rate

**Symptoms:**
```
predictive_scaling_rpc_errors_total increasing rapidly
```

**Solutions:**

1. **Check detailed logs:**
   ```bash
   kubectl logs -n greenscale -l app=predictive-scaling-engine --tail=100 | grep "❌"
   ```

2. **Verify service dependencies:**
   ```bash
   # Check sustainability-signals
   kubectl get pods -n greenscale -l app=sustainability-signals

   # Check etcd
   kubectl get pods -n datastore -l app=etcd

   # Check K8s Metrics API
   kubectl top nodes  # Should return data
   ```

### Low Model Accuracy

**Symptoms:**
```
predictive_scaling_model_accuracy < 0.70
```

**Solutions:**

1. **Increase training data:**
   - Change `TRAINING_DAYS` to 14 or 30 days
   - Ensure Prometheus has sufficient retention

2. **Check data quality:**
   ```bash
   kubectl exec -n greenscale $POD -- python -c "
   from data_collector import DataCollector
   collector = DataCollector()
   df = collector.collect_historical_data(days=7)
   print(df.describe())
   print(f'Null values: {df.isnull().sum().sum()}')
   "
   ```

3. **Tune hyperparameters:**
   - Edit `models.py`: Adjust `max_depth`, `n_estimators`, `learning_rate`
   - Re-train model

---

## Performance Benchmarks

Based on production testing:

| Metric | Value | Notes |
|--------|-------|-------|
| **Inference Latency (P50)** | ~50ms | Single prediction |
| **Inference Latency (P95)** | ~100ms | Single prediction |
| **Inference Latency (P99)** | ~150ms | Single prediction |
| **RPC Latency (P95)** | <500ms | Including network overhead |
| **Throughput** | 50-100 RPS | Per pod |
| **Model Size** | 1-3 MB | Depends on data size |
| **Memory Usage** | ~200 MB | Per pod |
| **CPU Usage** | 0.1-0.2 cores | Idle state |
| **CPU Usage** | 0.5-1.0 cores | During inference |
| **Model Accuracy (R²)** | 0.85-0.95 | Varies by workload |

---

## Production Deployment

### High Availability

**Recommended Configuration:**

```yaml
spec:
  replicas: 2  # Multiple replicas for redundancy
  strategy:
    type: RollingUpdate
    rollingUpdate:
      maxSurge: 1
      maxUnavailable: 0  # Zero-downtime updates
```

### Resource Limits

```yaml
resources:
  requests:
    cpu: 200m
    memory: 256Mi
  limits:
    cpu: 1000m
    memory: 512Mi
```

### Model Persistence

**Use PersistentVolumeClaim for model storage:**

```yaml
volumes:
- name: model-storage
  persistentVolumeClaim:
    claimName: predictive-models-pvc

volumeMounts:
- name: model-storage
  mountPath: /models
```

### Monitoring Alerts

**Critical Alerts:**

```yaml
# Model not loaded
- alert: PredictiveEngineModelNotLoaded
  expr: predictive_scaling_model_loaded == 0
  for: 5m
  annotations:
    summary: "Predictive Engine model not loaded"

# High error rate
- alert: PredictiveEngineHighErrorRate
  expr: rate(predictive_scaling_rpc_errors_total[5m]) / rate(predictive_scaling_rpc_requests_total[5m]) > 0.05
  for: 5m
  annotations:
    summary: "Predictive Engine error rate > 5%"

# Low model accuracy
- alert: PredictiveEngineLowAccuracy
  expr: predictive_scaling_model_accuracy < 0.70
  for: 15m
  annotations:
    summary: "Predictive Engine model accuracy < 70%"

# Service down
- alert: PredictiveEngineDown
  expr: up{job="predictive-scaling-engine"} == 0
  for: 1m
  annotations:
    summary: "Predictive Engine service is down"
```

---

## Related Documentation

- **Main README:** `pkg/predictive_scaling_engine/README.md`
- **Consolidation Engine Integration:** `pkg/consolidation_engine/SERVICE_DOCUMENTATION.md`
- **Sustainability Signals:** `pkg/sustainability_signals/README.md`
- **Training Script:** `train.py`, `train_mock.py`
- **Data Collector:** `data_collector.py`
- **Model Architecture:** `models.py`
