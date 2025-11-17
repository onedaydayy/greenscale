# Predictive Scaling Engine

Machine learning-powered Kubernetes scaling service for workload prediction and sustainability optimization (GreenScale CSC3104 Group 11).

---

## Quick Start

### Prediction Testing

```bash
# Port forward gRPC endpoint
kubectl port-forward -n greenscale svc/predictive-scaling-engine 50054:50054

# Run prediction tests
python test_predictive.py
```

---

## How Predictions Work

**Training Pipeline (Historical Data):**
- Data Collector fetches 7 days of historical data from Prometheus
- Features engineered: time-based (hour, day_of_week), minute-level lags (1,2,5,10 min), rolling stats (mean, std), trends
- Environmental data: carbon intensity and HVAC temperature from Prometheus metrics
- Trains XGBoost regressors for CPU and memory predictions
- Model saved with metadata (version, accuracy, feature list)

**Inference Pipeline (Real-Time Data):**
- Collects real-time metrics from Kubernetes Metrics API (CPU/memory usage history)
- Queries sustainability_signals service via gRPC (current carbon intensity)
- Queries etcd for HVAC zone data (current temperature)
- Extracts real lag features from historical window (not hardcoded values)
- XGBoost model generates predictions (no heuristic overrides)
- Multi-cost optimizer makes scaling decision (energy, thermal, carbon, boot cost)

**Critical Requirement:** Training requires Prometheus with persistent storage (10Gi+, 15d retention) to maintain 7 days of historical metrics.

---

## Integrations

- **Kubernetes Metrics API** - Real-time CPU/memory usage collection
- **sustainability-signals (gRPC)** - Carbon intensity data (port 50053)
- **etcd** - HVAC zone temperature data
- **Consolidation Engine** - ML-powered workload consolidation decisions
- **Decision Engine** - Cost formula alignment for placement decisions
- **Prometheus** - Historical metrics for training, exported metrics for monitoring

---

## Prometheus Metrics

Key metrics exported on port 9000:

- `predictive_scaling_model_accuracy` - Model R² score (tracks prediction accuracy)
- `predictive_scaling_inference_latency_seconds` - ML inference latency
- `predictive_scaling_predictions_total` - Total predictions served
- `predictive_scaling_predicted_cpu_usage` - Last predicted CPU usage (0-1)
- `predictive_scaling_predicted_memory_usage` - Last predicted memory usage (0-1)
- `predictive_scaling_prediction_confidence` - Last prediction confidence (0-1)
- `predictive_scaling_rpc_latency_seconds` - gRPC RPC latency

Additional metrics: model health, service availability, error counts, recommended nodes.

---

## Training & Model Management

### Bootstrap Model (Automatic on First Deployment)

On first deployment, an initContainer automatically runs `train_mock.py` to create a placeholder model:

```bash
# This happens automatically - no action needed
# Creates a dummy model that predicts ~50% (random baseline)
# Allows service to start immediately without waiting for 7 days of data
```

**IMPORTANT:** This bootstrap model is NOT production-ready. It's only a placeholder to allow the service to start.

### Production Training (Required for Real Predictions)

After Prometheus has collected 7+ days of data, train the real model:

```bash
# Find a running pod
POD=$(kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n greenscale \
  -l app=predictive-scaling-engine -o jsonpath='{.items[0].metadata.name}')

# Run training inside the cluster
kubectl --kubeconfig k3s-kubeconfig.yaml exec -n greenscale $POD -- python train.py

# Verify model was created
kubectl --kubeconfig k3s-kubeconfig.yaml exec -n greenscale $POD -- \
  ls -lh /models/model.pkl

# Restart pods to load new model
kubectl --kubeconfig k3s-kubeconfig.yaml rollout restart deployment -n greenscale \
  predictive-scaling-engine
```

### Training Requirements

**Critical Prerequisites:**
- Prometheus with persistent storage (10Gi+ recommended, 15d retention)
- 7+ days of historical metrics available in Prometheus
- sustainability-signals service running (for carbon intensity)
- bms-data-feeder service running (for HVAC temperature)

**Required Prometheus Metrics:**
- `node_cpu_seconds_total` (CPU usage from node_exporter)
- `node_memory_MemAvailable_bytes` (memory usage from node_exporter)
- `greenscale_carbon_intensity_gco2_kwh` (from sustainability-signals)
- `bms_feeder_zone_temperature_celsius` (from bms-data-feeder)

**Verify Prometheus Storage:**
```bash
# Check Prometheus has persistent storage
kubectl --kubeconfig k3s-kubeconfig.yaml get pvc -n monitoring
# Should show: prometheus-monitoring-kube-prometheus-prometheus-db-* (10Gi)

# Check retention policy
kubectl --kubeconfig k3s-kubeconfig.yaml get prometheus -n monitoring \
  monitoring-kube-prometheus-prometheus -o jsonpath='{.spec.retention}'
# Should output: 15d
```

### Training Timeline

| Day | Action | Status |
|-----|--------|--------|
| Day 0 | Deploy cluster with Prometheus persistence | Ready |
| Day 1-6 | Wait for metrics collection | Collecting data |
| Day 7 | Run `python train.py` | Ready to train |
| Day 8+ | Service uses production model | Production-ready |

**Behavior:** Training now fails fast with clear error messages if Prometheus data is unavailable (no silent fallback to mock data).

---

## Testing

**Unit and integration tests in root & package:**
- `test_predictive.py` - Test predictions and API health
- `test_consolidation_ml.py` - Test integration with Consolidation Engine
- `test_extreme_load.py` - Stress test scenario

**How to run:**
```bash
python test_predictive.py
```

---

## Decision Logic

Simple threshold-based scaling recommendations:
- **Scale Up**: Predicted CPU > 85% utilization
- **Scale Down**: Predicted CPU < 30% utilization
- **Maintain**: Predicted CPU between 30-85%

Confidence scores indicate certainty of the recommendation (higher confidence when further from thresholds).