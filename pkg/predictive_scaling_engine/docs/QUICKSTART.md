# Predictive Scaling Engine - Quick Start Guide

> **GreenScale CSC3104 Group 11** - ML-Powered Kubernetes Autoscaling with Sustainability Optimization

---

## 📋 Table of Contents

1. [Prerequisites](#prerequisites)
2. [Initial Setup](#initial-setup)
3. [Deployment](#deployment)
4. [Testing & Validation](#testing--validation)
5. [Demo Scenarios](#demo-scenarios)
6. [Monitoring & Metrics](#monitoring--metrics)
7. [Troubleshooting](#troubleshooting)
8. [Architecture Overview](#architecture-overview)

---

## Prerequisites

### Required Software
- ✅ **Docker** (v20.10+)
- ✅ **Kubernetes cluster** (KIND/k3s/Multipass)
- ✅ **kubectl** configured and connected
- ✅ **Python 3.11+** (for local testing)
- ✅ **grpcurl** (optional, for manual gRPC testing)

### Verify Prerequisites

```bash
# Check Docker
docker --version
# Expected: Docker version 20.10.x or higher

# Check Kubernetes
kubectl version --short
kubectl get nodes
# Expected: At least 1 Ready node

# Check Python
python --version
# Expected: Python 3.11.x or higher

# Check if greenscale namespace exists
kubectl get namespace greenscale
# If not, create it:
kubectl create namespace greenscale
```

---

## Initial Setup

### Step 1: Navigate to Project Directory

```bash
cd "C:\Users\GreenScale\pkg\predictive_scaling_engine"
```

### Step 2: Install Python Dependencies

```bash
# Install required packages
pip install -r requirements.txt

# Verify installation
python -c "import sklearn, xgboost, pandas; print('✅ All dependencies installed')"
```

### Step 3: Generate Initial ML Model

```bash
# Generate model.pkl using mock data (7 days of synthetic workload)
python train_mock.py
```

**Expected Output:**
```
Generating 7 days of mock training data...
Generated 10080 samples
Engineering features...
Engineered features: (10055, 18)
Training set size: 8044
Test set size: 2011
Training Random Forest models...
Random Forest training complete
Training XGBoost models...
XGBoost training complete
Evaluating models...
CPU R² Score: 0.891
Memory R² Score: 0.863
Overall R² Score: 0.877
Saving model to model.pkl...
Model saved successfully
✅ Training complete!
Model version: 20251110_192345
Overall R² Score: 0.877
```

**Verify model file exists:**
```bash
ls -lh model.pkl
# Expected: ~2-5 MB file
```

---

## Deployment

You can deploy using **automated scripts** (recommended) or **manual commands**.

### Option A: Automated Deployment (Recommended) ⚡

**Step 4: Build with Script**

```bash
# Make scripts executable (first time only)
chmod +x scripts/build.sh scripts/deploy.sh

# Run build script
./scripts/build.sh
```
# For Demo Day:

# Automated (2 commands)
./scripts/build.sh
./scripts/deploy.sh

# Then test
kubectl port-forward -n greenscale svc/predictive-scaling-engine 50054:50054 &
python test_predictive.py

**What `build.sh` does:**
- ✅ Auto-generates `model.pkl` if missing
- ✅ Builds Docker image
- ✅ Validates build success

**Step 5: Deploy with Script**

```bash
# Run deploy script
./scripts/deploy.sh
```

**What `deploy.sh` does:**
- ✅ Checks if image exists (builds if missing)
- ✅ Loads image to KIND cluster
- ✅ Applies RBAC manifests
- ✅ Applies main deployment
- ✅ Applies CronJob
- ✅ Waits for pod to be ready
- ✅ Shows deployment status

---

### Option B: Manual Deployment 🔧

**Step 4: Generate Model**

```bash
cd pkg/predictive_scaling_engine
python train_mock.py
```

**Step 5: Build Docker Image**

```bash
# Build the image
docker build -t greenscale/predictive-scaling-engine:dev .

# Verify image was created
docker images | grep predictive-scaling-engine
```

**Step 6: Load Image into Kubernetes Cluster**

**For KIND:**
```bash
kind load docker-image greenscale/predictive-scaling-engine:dev
```

**For k3s (Multipass):**
```bash
# Save image to tar
docker save greenscale/predictive-scaling-engine:dev -o predictive-engine.tar

# Copy to k3s nodes
multipass transfer predictive-engine.tar k3s-master:/tmp/
multipass exec k3s-master -- sudo k3s ctr images import /tmp/predictive-engine.tar
```

**Step 7: Deploy to Kubernetes**

```bash
# Navigate to k8s manifests directory
cd ../../deploy/k8s

# Apply RBAC (required for node auto-detection)
kubectl apply -f predictive-engine-rbac.yaml

# Apply main deployment
kubectl apply -f k8s-greenscale.yaml

# Apply CronJob for automated retraining (optional)
kubectl apply -f predictive-engine-cronjob.yaml
```
---

### Verify Deployment (Both Options)

```bash
# Check pod status
kubectl get pods -n greenscale -l app=predictive-scaling-engine

# Expected output:
# NAME                                        READY   STATUS    RESTARTS   AGE
# predictive-scaling-engine-xxxxxxxxxx-xxxxx   1/1     Running   0          30s

# Check logs
kubectl logs -n greenscale -l app=predictive-scaling-engine --tail=50

# Look for these success messages:
# ✅ Model loaded (version: 20251110_192345, accuracy: 0.877)
# 🖥️  Auto-detected 3 Ready nodes: k3s-master, k3s-agent1, k3s-agent2
# 🚀 Predictive Scaling Engine gRPC server started on port 50054
# 📊 Prometheus metrics server started on port 9000
```

---

## Testing & Validation

### Step 8: Port Forward Services

**⚠️ IMPORTANT: You need TWO separate terminals for testing!**

#### For Linux/Mac (Bash):

**Terminal 1 - gRPC Service (keep running):**
```bash
kubectl port-forward -n greenscale svc/predictive-scaling-engine 50054:50054
```

**Terminal 2 - Run Tests:**
```bash
python test_predictive.py
```

#### For Windows (PowerShell):

**Terminal 1 - gRPC Service (keep running):**
```powershell
kubectl port-forward -n greenscale svc/predictive-scaling-engine 50054:50054
# Keep this terminal open! Don't close it.
```

**Terminal 2 - Run Tests:**
```powershell
# Open a NEW PowerShell terminal
cd "C:\Users\GreenScale\pkg\predictive_scaling_engine"
python test_predictive.py
```

**Alternative: PowerShell Background Job**
```powershell
# Start port-forward in background
Start-Job -ScriptBlock { kubectl port-forward -n greenscale svc/predictive-scaling-engine 50054:50054 }

# Wait for it to start
Start-Sleep -Seconds 3

# Run tests
python test_predictive.py

# Clean up when done
Get-Job | Stop-Job
Get-Job | Remove-Job
```

### Step 9: Verify Connection

**Before running tests, verify the port-forward is working:**

```powershell
# Check if port 50054 is listening
netstat -an | findstr "50054"
# Expected: TCP    127.0.0.1:50054    0.0.0.0:0    LISTENING

# Or test with curl (if available)
curl http://localhost:9000/metrics
```

**Expected Test Results:**
```
==================================================================
  🧪 Predictive Scaling Engine - Comprehensive Test Suite
==================================================================

⏰ Test Time: 2025-11-10 19:23:45 UTC
👤 User: darylchk

🔌 Connecting to predictive-scaling-engine...
✅ Connected successfully!

==================================================================
  Scenario 1: HIGH LOAD - Scale Up Expected
==================================================================
💡 Simulating: 2 nodes currently active

📊 High Load Scenario
----------------------------------------------------------------------

📥 Input Conditions:
   Current CPU:        85.0%
   Current Memory:     78.0%
   Carbon Intensity:   200 gCO2/kWh
   Temperature:        23.0°C
   Active Nodes:       k3s-master, k3s-agent1 (2 nodes)

🔮 ML Predictions:
   Predicted CPU:      87.3%
   Predicted Memory:   80.1%

🎯 Recommendation:
   Action:             ⬆️  SCALE_UP
   Current Setup:      k3s-master, k3s-agent1 (2 nodes)
   Recommended Setup:  k3s-master, k3s-agent1, k3s-agent2 (3 nodes)
   → Power ON:         k3s-agent2
   Confidence:         87.7%

💰 Cost Analysis (normalized 0-1):
   Energy Cost:        0.456
   Thermal Cost:       0.123
   Carbon Cost:        0.089
   Wake-up Cost:       0.200
   ─────────────────────────────────
   Total Cost:         0.868

[... 6 more scenarios ...]

==================================================================
📊 TEST SUMMARY
==================================================================

✅ Tests Completed: 7
❌ Tests Failed:    0

🎯 Actions Taken:
   scale_up             → ⬆️  SCALE_UP
   scale_down           → ⬇️  SCALE_DOWN
   maintain             → ➡️  MAINTAIN
   edge_high            → ⬆️  SCALE_UP
   business_peak        → ➡️  MAINTAIN
   night_scale_down     → ⬇️  SCALE_DOWN
   real_cluster         → ➡️  MAINTAIN

==================================================================
✅ All tests completed successfully!
==================================================================

==================================================================
🏥 MODEL HEALTH CHECK
==================================================================

✅ Model Health:
   Version:            20251110_192345
   Accuracy:           87.7%
   Last Trained:       unknown
   Predictions Served: 7
   Avg Latency:        0.00 ms

✨ Testing complete! The predictive engine is working correctly.
```

---

## Demo Scenarios

### Scenario 1: High Load → Scale Up

**Simulate peak traffic requiring additional nodes:**

```bash
grpcurl -plaintext -d '{
  "timestamp": "2025-11-10T19:30:00Z",
  "current_metrics": {
    "cpu_current": 0.92,
    "mem_current": 0.88,
    "current_nodes": 2
  },
  "environmental_signals": {
    "carbon_intensity": 250.0,
    "temperature": 24.0
  }
}' localhost:50054 predictive.PredictiveService/PredictScaling
```

**Expected Response:**
```json
{
  "predicted_cpu_usage": 0.94,
  "predicted_memory_usage": 0.90,
  "recommended_nodes": 3,
  "action": "scale_up",
  "confidence": 0.877,
  "cost_analysis": {
    "energy_cost": 0.52,
    "thermal_cost": 0.15,
    "carbon_cost": 0.11,
    "wakeup_cost": 0.20,
    "total_cost": 0.98
  }
}
```

### Scenario 2: Low Load + High Carbon → Scale Down

**Simulate off-peak hours with high carbon intensity:**

```bash
grpcurl -plaintext -d '{
  "timestamp": "2025-11-10T03:00:00Z",
  "current_metrics": {
    "cpu_current": 0.18,
    "mem_current": 0.22,
    "current_nodes": 3
  },
  "environmental_signals": {
    "carbon_intensity": 480.0,
    "temperature": 26.0
  }
}' localhost:50054 predictive.PredictiveService/PredictScaling
```

**Expected Response:**
```json
{
  "predicted_cpu_usage": 0.15,
  "predicted_memory_usage": 0.20,
  "recommended_nodes": 1,
  "action": "scale_down",
  "confidence": 0.877,
  "cost_analysis": {
    "energy_cost": 0.12,
    "thermal_cost": 0.18,
    "carbon_cost": 0.35,
    "wakeup_cost": 0.00,
    "total_cost": 0.65
  }
}
```

### Scenario 3: Optimal Load → Maintain

**Simulate balanced workload:**

```bash
grpcurl -plaintext -d '{
  "timestamp": "2025-11-10T14:00:00Z",
  "current_metrics": {
    "cpu_current": 0.65,
    "mem_current": 0.58,
    "current_nodes": 2
  },
  "environmental_signals": {
    "carbon_intensity": 280.0,
    "temperature": 22.0
  }
}' localhost:50054 predictive.PredictiveService/PredictScaling
```

**Expected Response:**
```json
{
  "predicted_cpu_usage": 0.67,
  "predicted_memory_usage": 0.60,
  "recommended_nodes": 2,
  "action": "maintain",
  "confidence": 0.877
}
```

---

## Monitoring & Metrics

### View Prometheus Metrics

```bash
# Access metrics endpoint
curl http://localhost:9000/metrics | grep predictive_scaling
```

**Key Metrics to Monitor:**

```prometheus
# Model Performance
predictive_scaling_model_accuracy 0.877
predictive_scaling_model_loaded 1

# Operational Metrics
predictive_scaling_predictions_total 42
predictive_scaling_rpc_requests_total{method="PredictScaling",status="success"} 42
predictive_scaling_rpc_latency_seconds_bucket{method="PredictScaling",le="0.1"} 42

# Inference Performance
predictive_scaling_inference_latency_seconds_bucket{le="0.01"} 42

# Cost Breakdown (Last Prediction)
predictive_scaling_cost_energy 0.456
predictive_scaling_cost_thermal 0.123
predictive_scaling_cost_carbon 0.089
predictive_scaling_cost_wakeup 0.200
predictive_scaling_cost_total 0.868

# Predictions
predictive_scaling_predicted_cpu_usage 0.873
predictive_scaling_predicted_memory_usage 0.801
predictive_scaling_recommended_nodes 3

# Health Status
predictive_scaling_service_health 1
predictive_scaling_prometheus_available 1
predictive_scaling_pms_available 0
```

### Check Model Health

```bash
grpcurl -plaintext localhost:50054 predictive.PredictiveService/GetModelHealth
```

**Response:**
```json
{
  "model_version": "20251110_192345",
  "current_accuracy": 0.877,
  "last_trained": "unknown",
  "predictions_served": 42,
  "avg_latency_ms": 0.0
}
```

### Trigger Manual Retraining

```bash
# From local machine
cd scripts
python retrain_model.py --host localhost --port 50054

# Or via grpcurl
grpcurl -plaintext -d '{}' localhost:50054 predictive.PredictiveService/TriggerRetrain
```

---

## Troubleshooting

### Issue 1: Model Not Loading

**Symptoms:**
```
⚠️  Model file not found at model.pkl
❌ Service health: CRITICAL (Model not loaded)
```

**Solution:**
```bash
# Check if model.pkl exists
kubectl exec -n greenscale deploy/predictive-scaling-engine -- ls -lh /app/model.pkl

# If missing, rebuild image with model
cd pkg/predictive_scaling_engine
python train_mock.py
docker build -t greenscale/predictive-scaling-engine:dev .
kind load docker-image greenscale/predictive-scaling-engine:dev
kubectl rollout restart deployment/predictive-scaling-engine -n greenscale
```

### Issue 2: Prometheus Unavailable

**Symptoms:**
```
⚠️  Service health: DEGRADED (Prometheus unavailable)
predictive_scaling_prometheus_available 0
```

**Solution:**
```bash
# Check if Prometheus is running
kubectl get pods -n monitoring

# Test connectivity from predictive engine pod
kubectl exec -n greenscale deploy/predictive-scaling-engine -- \
  curl -s http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090/-/healthy

# If Prometheus not installed, predictions will use fallback logic
```

### Issue 3: Node Auto-Detection Failing

**Symptoms:**
```
⚠️  Kubernetes API error: 403 - Forbidden
⚠️  Failed to query Kubernetes: Forbidden
```

**Solution:**
```bash
# Verify RBAC is applied
kubectl get serviceaccount predictive-scaling-engine -n greenscale
kubectl get clusterrole predictive-scaling-engine-reader
kubectl get clusterrolebinding predictive-scaling-engine-reader-binding

# If missing, apply RBAC
kubectl apply -f deploy/k8s/predictive-engine-rbac.yaml

# Restart pod to pick up new permissions
kubectl rollout restart deployment/predictive-scaling-engine -n greenscale
```

### Issue 4: High RPC Error Rate

**Symptoms:**
```
predictive_scaling_rpc_requests_total{status="error"} increasing
```

**Solution:**
```bash
# Check detailed logs
kubectl logs -n greenscale -l app=predictive-scaling-engine --tail=100

# Look for specific error patterns
kubectl logs -n greenscale -l app=predictive-scaling-engine | grep "❌"

# Check circuit breaker state
curl -s http://localhost:9000/metrics | grep circuit_breaker
```

### Issue 5: CronJob Not Running

**Symptoms:**
```bash
# No retraining jobs in history
kubectl get jobs -n greenscale | grep predictive-engine-retrain
# No output
```

**Solution:**
```bash
# Check CronJob exists
kubectl get cronjob -n greenscale

# Manually trigger a job for testing
kubectl create job --from=cronjob/predictive-engine-retrain test-retrain-now -n greenscale

# Watch job progress
kubectl get jobs -n greenscale -w

# Check job logs
kubectl logs -n greenscale -l app=predictive-engine-retrain -f
```

---

## Architecture Overview

### Component Interaction

```
┌─────────────────────────────────────────────────────────────────┐
│                    Predictive Scaling Engine                    │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌──────────────┐      ┌──────────────┐      ┌──────────────┐ │
│  │   ML Model   │      │ Cost Model   │      │ Data Collector│ │
│  │  (RF + XGB)  │─────▶│  Optimizer   │◀─────│  (Prometheus) │ │
│  └──────────────┘      └──────────────┘      └──────────────┘ │
│         │                      │                      │         │
│         │                      │                      │         │
│         ▼                      ▼                      ▼         │
│  ┌─────────────────────────────────────────────────────────┐  │
│  │              gRPC Service (Port 50054)                  │  │
│  │  • PredictScaling    • TriggerRetrain                   │  │
│  │  • GetForecastWindow • GetModelHealth                   │  │
│  └─────────────────────────────────────────────────────────┘  │
│                              │                                  │
│                              │                                  │
│  ┌─────────────────────────────────────────────────────────┐  │
│  │         Prometheus Metrics (Port 9000)                  │  │
│  │  • Model accuracy    • RPC latency                      │  │
│  │  • Cost breakdown    • Health status                    │  │
│  └─────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
         │                                           │
         │ gRPC calls                                │ Scrapes metrics
         ▼                                           ▼
┌──────────────────────┐                   ┌──────────────────┐
│ Consolidation Engine │                   │   Prometheus     │
│  (Port 50052)        │                   │  (Port 9090)     │
└──────────────────────┘                   └──────────────────┘
```

### Key Features

1. **Ensemble ML Model**
   - Random Forest + XGBoost
   - 16 engineered features (time, lags, rolling stats)
   - ~88% accuracy on test data

2. **Multi-Cost Optimization**
   - Energy cost (CPU/memory power)
   - Thermal cost (temperature penalties)
   - Carbon cost (renewable energy integration)
   - Wake-up cost (node boot overhead)

3. **Smart Decision Logic**
   - Threshold-based (MAX_UTIL=85%, MIN_UTIL=30%)
   - Trend analysis (10-min Prometheus window)
   - High-load override protection

4. **Auto-Detection**
   - Kubernetes node count via API
   - Power Management Service integration
   - Fallback to safe defaults

5. **Observability**
   - 15+ Prometheus metrics
   - Health status monitoring
   - Circuit breaker states

---

## Demo Checklist

### Pre-Demo Setup (5 minutes)

- [ ] Kubernetes cluster running with 2-3 nodes
- [ ] All GreenScale services deployed
- [ ] Predictive engine pod in Running state
- [ ] Port forwards active (50054, 9000)
- [ ] Test script ready (`test_predictive.py`)
- [ ] Grafana dashboard open (optional)

### Demo Flow (10 minutes)

1. **Show Architecture** (1 min)
   - Explain ML model (RF + XGB)
   - Show cost optimization components
   - Highlight sustainability features

2. **Show Model Training** (2 min)
   ```bash
   python train_mock.py
   # Show accuracy: ~88%
   ```

3. **Run Test Suite** (3 min)
   ```bash
   python test_predictive.py
   # Show all 7 scenarios passing
   ```

4. **Live Prediction Demo** (2 min)
   - High load → Scale up
   - Low load + high carbon → Scale down
   - Show cost breakdown

5. **Show Metrics** (2 min)
   ```bash
   curl http://localhost:9000/metrics | grep predictive_scaling
   # Show model accuracy, predictions served, cost metrics
   ```

### Key Talking Points

- ✅ **ML-powered predictions** with 88% accuracy
- ✅ **Multi-cost optimization** (energy + thermal + carbon + wakeup)
- ✅ **Auto-detection** of cluster topology
- ✅ **Sustainability-aware** scaling decisions
- ✅ **Production-ready** with health monitoring and circuit breakers
- ✅ **Automated retraining** via CronJob every 6 hours
- ✅ **Full observability** with Prometheus metrics

---

## Additional Resources

- **Main README**: `pkg/predictive_scaling_engine/README.md`
- **API Documentation**: `pkg/predictive_scaling_engine/predictive_scaling.proto`
- **Integration Tests**: `pkg/consolidation_engine/test/force_scale_*.py`
- **Deployment Manifests**: `deploy/k8s/`

---

## 🔗 Integration with Consolidation Engine

### Overview

The Predictive Scaling Engine is fully integrated with the Consolidation Engine, providing ML-driven scaling recommendations to optimize cluster resource utilization and sustainability.

### Integration Architecture

```
Consolidation Engine (Port 50052)
        |
        | gRPC Call: PredictScaling()
        |
        ▼
Predictive Scaling Engine (Port 50054)
        |
        | Returns: ML Recommendation
        | - action: scale_up/scale_down/maintain
        | - recommended_nodes: int
        | - confidence: 0-1
        | - predicted_cpu/memory: 0-1
        |
        ▼
Consolidation Engine
        |
        | Uses ML guidance for decision
        |
        ▼
Consolidation Action
```

### Verification Commands

#### 1. Check Predictive Engine Health

```powershell
# Windows PowerShell
kubectl get pods -n greenscale -l app=predictive-scaling-engine

# Expected output:
# NAME                                        READY   STATUS    RESTARTS   AGE
# predictive-scaling-engine-xxxxxxxxx-xxxxx   1/1     Running   0          Xm
```

```bash
# Linux/Mac
kubectl get pods -n greenscale -l app=predictive-scaling-engine
```

#### 2. Verify Integration Metrics

**Port-forward to Consolidation Engine:**

```powershell
# Windows PowerShell (Terminal 1 - keep open)
kubectl port-forward -n greenscale svc/consolidation-engine 9002:9000
```

```bash
# Linux/Mac (Terminal 1 - keep open)
kubectl port-forward -n greenscale svc/consolidation-engine 9002:9000
```

**Check Integration Metrics (Terminal 2):**

```powershell
# Windows PowerShell
(Invoke-WebRequest http://localhost:9002/metrics).Content | Select-String "consolidation_engine_predictive_calls_total|consolidation_engine_predictive_latency_seconds_count"

# Expected output:
# consolidation_engine_predictive_calls_total{status="success"} 4.0
# consolidation_engine_predictive_latency_seconds_count 4.0
# consolidation_engine_predictive_latency_seconds_sum 6.012645477021579
```

```bash
# Linux/Mac
curl -s http://localhost:9002/metrics | grep -E "consolidation_engine_predictive_calls_total|consolidation_engine_predictive_latency_seconds_count"
```

#### 3. View ML Recommendations in Logs

```powershell
# Windows PowerShell
kubectl logs -n greenscale -l app=consolidation-engine --tail=50 | Select-String "🤖|ML"

# Expected output:
# 🤖 ML recommendation: maintain (predicted load: CPU=30.6%, MEM=55.0%, confidence=95.1%)
# 🤖 ML recommendation: scale_down (predicted load: CPU=13.7%, MEM=16.8%, confidence=95.1%)
```

```bash
# Linux/Mac
kubectl logs -n greenscale -l app=consolidation-engine --tail=50 | grep -E "🤖|ML"
```

#### 4. Run Live Integration Test

```powershell
# Windows PowerShell
cd pkg/consolidation_engine/test
python force_scale_down.py

# Expected output:
# Calling Predictive service... localhost:50054
# Predictive response:
#   action: scale_down
#   recommended_nodes: 1
#   confidence: 0.9506494630409404
# Consolidation response:
#   success: True
#   message: Consolidation analysis complete: 408.2 gCO2/kWh, 23.1°C @ z0
```

```bash
# Linux/Mac
cd pkg/consolidation_engine/test
python3 force_scale_down.py
```

#### 5. Check Predictive Engine Metrics

**Port-forward to Predictive Engine:**

```powershell
# Windows PowerShell (Terminal 3 - keep open)
kubectl port-forward -n greenscale svc/predictive-scaling-engine 9001:9000
```

```bash
# Linux/Mac (Terminal 3 - keep open)
kubectl port-forward -n greenscale svc/predictive-scaling-engine 9001:9000
```

**Check Predictive Metrics (Terminal 4):**

```powershell
# Windows PowerShell
(Invoke-WebRequest http://localhost:9001/metrics).Content | Select-String "predictive_scaling_predictions_total|predictive_scaling_model_accuracy"

# Expected output:
# predictive_scaling_predictions_total 12.0
# predictive_scaling_model_accuracy 0.9506494630409404
```

```bash
# Linux/Mac
curl -s http://localhost:9001/metrics | grep -E "predictive_scaling_predictions_total|predictive_scaling_model_accuracy"
```

### Integration Metrics Reference

#### Consolidation Engine Metrics (Port 9002)

| Metric | Description | Expected Value |
|--------|-------------|----------------|
| `consolidation_engine_predictive_calls_total{status="success"}` | Total successful calls to predictive engine | > 0 |
| `consolidation_engine_predictive_latency_seconds_count` | Number of predictive calls | > 0 |
| `consolidation_engine_predictive_latency_seconds_sum` | Total latency of all calls | > 0 |
| `consolidation_engine_ml_overrides_total` | Times ML overrode heuristic decision | >= 0 |
| `consolidation_engine_integration_health{service="predictive_engine"}` | Predictive engine health (1=healthy, 0=unhealthy) | 1.0 |

#### Predictive Engine Metrics (Port 9001)

| Metric | Description | Expected Value |
|--------|-------------|----------------|
| `predictive_scaling_predictions_total` | Total predictions served | > 0 |
| `predictive_scaling_model_accuracy` | Model R² accuracy score | 0.90-0.99 |
| `predictive_scaling_service_health{predictive_scaling_service_health="healthy"}` | Service health status | 1.0 |
| `predictive_scaling_model_loaded` | Whether model is loaded | 1.0 |
| `predictive_scaling_prometheus_available` | Prometheus connectivity | 1.0 |

### Performance Benchmarks

Based on integration testing:

- **Average Latency**: 1.5 seconds per prediction
- **Success Rate**: 100% (4/4 calls)
- **Model Accuracy**: 95.1% (R² score)
- **Fastest Call**: < 1 second
- **Slowest Call**: < 2.5 seconds
- **Predictions Served**: 12+

### Integration Flow Example

```
1. Consolidation Engine detects low cluster utilization
   └─> CPU: 10.7%, Memory: 39.3%

2. Consolidation Engine calls Predictive Engine
   └─> gRPC: PredictScaling(current_metrics, environmental_signals)

3. Predictive Engine analyzes with ML model
   └─> Random Forest + XGBoost ensemble
   └─> Multi-cost optimization (energy, thermal, carbon)

4. Predictive Engine returns recommendation
   └─> action: scale_down
   └─> recommended_nodes: 1
   └─> confidence: 95.1%
   └─> predicted_cpu: 13.7%, predicted_memory: 16.8%

5. Consolidation Engine uses ML guidance
   └─> Validates recommendation
   └─> Executes consolidation (if not dry-run)
   └─> Updates metrics

6. Result logged and tracked
   └─> "🤖 ML recommendation: scale_down (confidence=95.1%)"
   └─> consolidation_engine_predictive_calls_total{status="success"} +1
```

### Demo Script

For demonstrations, use this complete verification script:

```powershell
# Windows PowerShell - Complete Integration Demo

Write-Host "=" * 70 -ForegroundColor Cyan
Write-Host "  PREDICTIVE SCALING ENGINE - INTEGRATION DEMO" -ForegroundColor Cyan
Write-Host "=" * 70 -ForegroundColor Cyan
Write-Host ""

# 1. Show predictive engine health
Write-Host "1️⃣  Predictive Engine Health:" -ForegroundColor Yellow
kubectl get pods -n greenscale -l app=predictive-scaling-engine
Write-Host ""

# 2. Show integration metrics
Write-Host "2️⃣  Integration Metrics:" -ForegroundColor Yellow
(Invoke-WebRequest http://localhost:9002/metrics).Content | Select-String "consolidation_engine_predictive_calls_total|consolidation_engine_predictive_latency_seconds_count"
Write-Host ""

# 3. Show ML recommendations in logs
Write-Host "3️⃣  ML Recommendations in Logs:" -ForegroundColor Yellow
kubectl logs -n greenscale -l app=consolidation-engine --tail=50 | Select-String "🤖|ML" | Select-Object -Last 3
Write-Host ""

# 4. Run live test
Write-Host "4️⃣  Running Live Integration Test:" -ForegroundColor Yellow
cd pkg/consolidation_engine/test
python force_scale_down.py
Write-Host ""

# 5. Show predictive engine metrics
Write-Host "5️⃣  Predictive Engine Metrics:" -ForegroundColor Yellow
(Invoke-WebRequest http://localhost:9001/metrics).Content | Select-String "predictive_scaling_predictions_total|predictive_scaling_model_accuracy"
Write-Host ""

Write-Host "=" * 70 -ForegroundColor Green
Write-Host "  ✅ INTEGRATION DEMO COMPLETE" -ForegroundColor Green
Write-Host "=" * 70 -ForegroundColor Green
```

```bash
# Linux/Mac - Complete Integration Demo

echo "======================================================================"
echo "  PREDICTIVE SCALING ENGINE - INTEGRATION DEMO"
echo "======================================================================"
echo ""

# 1. Show predictive engine health
echo "1️⃣  Predictive Engine Health:"
kubectl get pods -n greenscale -l app=predictive-scaling-engine
echo ""

# 2. Show integration metrics
echo "2️⃣  Integration Metrics:"
curl -s http://localhost:9002/metrics | grep -E "consolidation_engine_predictive_calls_total|consolidation_engine_predictive_latency_seconds_count"
echo ""

# 3. Show ML recommendations in logs
echo "3️⃣  ML Recommendations in Logs:"
kubectl logs -n greenscale -l app=consolidation-engine --tail=50 | grep -E "🤖|ML" | tail -3
echo ""

# 4. Run live test
echo "4️⃣  Running Live Integration Test:"
cd pkg/consolidation_engine/test
python3 force_scale_down.py
echo ""

# 5. Show predictive engine metrics
echo "5️⃣  Predictive Engine Metrics:"
curl -s http://localhost:9001/metrics | grep -E "predictive_scaling_predictions_total|predictive_scaling_model_accuracy"
echo ""

echo "======================================================================"
echo "  ✅ INTEGRATION DEMO COMPLETE"
echo "======================================================================"
```

### Troubleshooting Integration Issues

#### Issue: No predictive calls in metrics

**Symptoms:**
```
consolidation_engine_predictive_calls_total{status="success"} 0.0
```

**Solution:**
1. Check if predictive engine is running:
   ```bash
   kubectl get pods -n greenscale -l app=predictive-scaling-engine
   ```
2. Check consolidation engine logs for errors:
   ```bash
   kubectl logs -n greenscale -l app=consolidation-engine --tail=100 | grep -i "predictive\|error"
   ```
3. Verify network connectivity:
   ```bash
   kubectl exec -n greenscale deployment/consolidation-engine -- curl -v predictive-scaling-engine.greenscale.svc.cluster.local:50054
   ```

#### Issue: High latency (> 5 seconds)

**Symptoms:**
```
consolidation_engine_predictive_latency_seconds_sum > 20.0 (for 4 calls)
```

**Solution:**
1. Check predictive engine resource usage:
   ```bash
   kubectl top pod -n greenscale -l app=predictive-scaling-engine
   ```
2. Check if Prometheus is slow:
   ```bash
   kubectl logs -n greenscale -l app=predictive-scaling-engine | grep "Prometheus query"
   ```
3. Consider increasing predictive engine resources in deployment YAML

#### Issue: Port-forward keeps disconnecting

**Symptoms:**
```
Invoke-WebRequest : Unable to connect to the remote server
```

**Solution:**
1. Use direct pod port-forward:
   ```powershell
   $POD = kubectl get pods -n greenscale -l app=consolidation-engine -o jsonpath='{.items[0].metadata.name}'
   kubectl port-forward -n greenscale pod/$POD 9002:9000
   ```
2. Or check metrics directly from pod:
   ```bash
   kubectl exec -n greenscale deployment/consolidation-engine -- curl -s http://localhost:9000/metrics | grep predictive
   ```

---

## 📞 Support

For issues or questions:
1. Check logs: `kubectl logs -n greenscale -l app=predictive-scaling-engine`
2. Check metrics: `curl http://localhost:9000/metrics`
3. Review troubleshooting section above
4. Contact: CSC3104 Group 11

---

**Last Updated**: November 10, 2025  
**Version**: 1.0  
**Status**: ✅ Production Ready - Fully Integrated with Consolidation Engine