# Predictive Scaling Engine

*An ML-powered Kubernetes scaling service for workload prediction and sustainability optimization — part of GreenScale (CSC3104 Group 11).*

---

## ✨ Overview

The Predictive Scaling Engine leverages machine learning (ensemble Random Forest + XGBoost) to forecast future CPU and memory demand, enabling smarter autoscaling, cost reduction, and sustainability-aware workload placement.

Designed for modular integration into GreenScale, it exposes prediction and retraining via gRPC, exports Prometheus metrics, auto-detects the cluster size, and runs on both KIND and Multipass clusters.

---

## 📦 Features

- **Ensemble ML model (Random Forest + XGBoost)**
- **Predicts next time-step CPU & memory usage**
- **Multi-cost optimizer (energy, thermal, carbon, boot weight)**
- **gRPC API for predictions and model health**
- **Manual and scheduled (CronJob) model retraining**
- **Prometheus metrics: accuracy, latency, cost, etc.**
- **Auto-detects Kubernetes node count**
- **Aligns cost formulas with Decision Engine**
- **Integrates with Consolidation Engine**

---

## 🚀 Quick Start

### 1. **Manual Prediction**

```bash
# Port forward gRPC endpoint
kubectl port-forward -n greenscale svc/predictive-scaling-engine 50054:50054

# Run prediction tests
python test_predictive.py
```

### 2. **Manual Retraining**

```bash
# Local CLI trigger
python scripts/retrain_model.py

# Or directly via gRPC (from inside the pod/image)
python scripts/retrain.py
```

### 3. **Scheduled Retraining**

Kubernetes CronJob (`deploy/k8s/predictive-engine-cronjob.yaml`):

```bash
kubectl apply -f deploy/k8s/predictive-engine-cronjob.yaml

# Manually test without waiting for schedule
kubectl create job --from=cronjob/predictive-engine-retrain test-retrain-now -n greenscale
kubectl logs -n greenscale -l app=predictive-engine-retrain -f
```

## 💡 How Predictions Work

- Data Collector fetches training data (Prometheus or mock)
- Features engineered: time, lags, rolling stats, etc.
- Trains RandomForest and XGBoost regressors per resource
- Prediction = mean of RF and XGB outputs
- Multi-cost optimizer makes scaling decision (energy, thermal, carbon, boot cost)
- gRPC API exposes PredictScaling and TriggerRetrain endpoints

---

## 🔗 API Reference

**gRPC Endpoints**
- `PredictScaling(PredictionRequest) → PredictionResponse`
- `TriggerRetrain(RetrainRequest) → RetrainResponse`
- `GetModelHealth(HealthRequest) → HealthResponse`

**Key Protobufs:**
- `PredictionRequest`: timestamp, current_metrics, environmental_signals
- `PredictionResponse`: predicted_cpu_usage, predicted_memory_usage, recommended_nodes, action, confidence, cost_analysis
- `RetrainRequest`, `RetrainResponse`
- `HealthRequest`, `HealthResponse`

---

## 📊 Prometheus Metrics

- `predictive_scaling_model_accuracy` — Model R² score
- `predictive_scaling_training_duration_seconds`
- `predictive_scaling_inference_latency_seconds`
- `predictive_scaling_predictions_total`
- `predictive_scaling_last_training_timestamp`
- `predictive_scaling_cost_energy`, `thermal`, `carbon`, `wakeup`, `total`
- `predictive_scaling_rpc_latency_seconds`

---

## 🛠️ Development & Customization

**Manual Local Train**  
Use mock data for development:

```bash
python train_mock.py
```

**Manual Retrain via CLI:**  
Script uses gRPC to trigger model retraining remotely:

```bash
python scripts/retrain_model.py --host localhost --port 50054
```

**Manual Retrain from Pod:**  
Script in the Docker image (for CronJob, Pod, or CI):

```bash
python scripts/retrain.py
```

---

## 🧪 Testing

**Unit and integration tests in root & package:**
- `test_predictive.py` — Test predictions and API health
- `test_consolidation_ml.py` — Test integration with Consolidation Engine
- `test_extreme_load.py` — Stress test scenario

**How to run:**
```bash
python test_predictive.py
```

---

## 💰 Cost Formula (aligned with Decision Engine)

```
Cost = wₑ*Energy + wₜ*Thermal + w꜀*Carbon + wₐ*Wakeup

Weights:
- wₑ = 1.0 (energy)
- wₜ = 0.5 (thermal)
- w꜀ = 0.5 (carbon)
- wₐ = 1.0 (boot/wakeup)
```

---

## 🏷️ Model Details

| Metric                | Value                  |
|-----------------------|-----------------------|
| Samples               | 10,000 (mock)         |
| CPU R² Score          | ~0.89                 |
| Memory R² Score       | ~0.86                 |
| Overall R² Score      | ~0.88                 |
| Training Time         | 6-10 sec              |
| Features              | time, lags, rolling   |
| Ensemble              | RF + XGB              |

---

## 🤖 Automation: Scheduled Retraining

- **Kubernetes CronJob** to automatically retrain every 6 hours.
- Ensures up-to-date predictions as workload patterns evolve.

---

## 👀 Monitoring

- Prometheus exports all metrics; dashboardable with Grafana.
- Logs expose retraining times, version number, and accuracy.

---

## 📝 Documentation & Troubleshooting

**Retrain Manually**
- Check logs for `Model retrained successfully`
- Examine accuracy in Prometheus

**Troubleshoot**
- If accuracy < 0.6, check data for outliers or NaNs
- If gRPC port unreachable, check port-forwarding/service/pod status
- If job fails, describe the Job and Pod for error messages

---


