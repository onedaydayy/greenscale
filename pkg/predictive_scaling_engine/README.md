# Predictive Scaling Engine

Multi-cost optimization engine for proactive Kubernetes node scaling based on workload prediction, energy efficiency, carbon intensity, and thermal management.

## Features

- **Hybrid ML Model**: Combines Random Forest and XGBoost for accurate workload prediction
- **Multi-Cost Optimization**: Integrates energy, thermal, carbon, and wake-up costs
- **gRPC API**: Real-time prediction and forecast endpoints
- **Prometheus Metrics**: Model health and performance monitoring
- **Automated Retraining**: Periodic model updates with latest cluster data

## Architecture

```
┌─────────────────────────────────────────────────────┐
│         Predictive Scaling Engine                   │
├─────────────────────────────────────────────────────┤
│  Data Collector  →  Feature Engineering             │
│       ↓                                              │
│  ML Models (RF + XGBoost)  →  Ensemble Prediction   │
│       ↓                                              │
│  Cost Optimizer  →  Multi-Objective Function        │
│       ↓                                              │
│  gRPC Server  →  Decision/Consolidation Engines     │
└─────────────────────────────────────────────────────┘
```

## Quick Start

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Generate Proto Code

```bash
python -m grpc_tools.protoc \
  -I. \
  --python_out=. \
  --grpc_python_out=. \
  predictive_scaling.proto
```

### 3. Train Initial Model

```bash
# Ensure Prometheus is accessible
export PROMETHEUS_BASE_URL="http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090"

python train.py
```

### 4. Start Server

```bash
python serve.py
```

## Testing

### Test Prediction (grpcurl)

```bash
grpcurl -plaintext \
  -d '{"timestamp":"2025-10-26T08:00:00Z","current_metrics":{"cpu_current":0.6,"mem_current":0.5},"environmental_signals":{"carbon_intensity":250,"temperature":22,"current_nodes":3}}' \
  localhost:50054 predictive.PredictiveService/PredictScaling
```

### Test Forecast Window

```bash
grpcurl -plaintext \
  -d '{"start_time":"2025-10-26T08:00:00Z","end_time":"2025-10-26T14:00:00Z","interval_minutes":60}' \
  localhost:50054 predictive.PredictiveService/GetForecastWindow
```

### Trigger Manual Retrain

```bash
grpcurl -plaintext \
  -d '{"data_source":"prometheus","lookback_days":7}' \
  localhost:50054 predictive.PredictiveService/TriggerRetrain
```

### Check Model Health

```bash
grpcurl -plaintext \
  -d '{}' \
  localhost:50054 predictive.PredictiveService/GetModelHealth
```

## Kubernetes Deployment

```bash
# Build image
docker build -t greenscale/predictive-scaling-engine:dev .

# Deploy to cluster
kubectl apply -f ../../deploy/k8s/k8s-predictive-engine.yaml

# Check status
kubectl get pods -n greenscale | grep predictive

# View logs
kubectl logs -n greenscale deploy/predictive-scaling-engine -f
```

## Prometheus Metrics

- `predictive_scaling_rpc_requests_total` - Total RPC requests by method and status
- `predictive_scaling_rpc_latency_seconds` - RPC latency histogram
- `predictive_scaling_model_accuracy` - Current model R² score
- `predictive_scaling_predictions_total` - Total predictions served

Access metrics: `http://localhost:9000/metrics`

## Cost Model Components

### 1. Energy Cost
- Based on node count and utilization
- Factors: idle power (50W), max power (150W)

### 2. Thermal Cost
- Optimal temperature: 20-24°C
- Penalty for temperature deviation and node density

### 3. Carbon Cost
- Grid carbon intensity (gCO2/kWh)
- Weighted by power consumption

### 4. Wake-up Cost
- Boot time overhead (30s per node)
- Energy consumed during boot

## Integration

### With Decision Engine

```python
import grpc
import predictive_scaling_pb2
import predictive_scaling_pb2_grpc

channel = grpc.insecure_channel('predictive-scaling-engine.greenscale.svc:50054')
stub = predictive_scaling_pb2_grpc.PredictiveServiceStub(channel)

request = predictive_scaling_pb2.PredictionRequest(
    timestamp="2025-10-26T08:00:00Z",
    current_metrics={"cpu_current": 0.6},
    environmental_signals={"carbon_intensity": 250}
)

response = stub.PredictScaling(request)
print(f"Recommended action: {response.action}")
print(f"Optimal nodes: {response.recommended_nodes}")
```

## Configuration

Environment variables:

- `PROMETHEUS_BASE_URL` - Prometheus server URL (default: monitoring service)
- `GRPC_PORT` - gRPC server port (default: 50054)
- `METRICS_PORT` - Prometheus metrics port (default: 9000)

## Model Retraining

### Manual

```bash
kubectl exec -it deploy/predictive-scaling-engine -n greenscale -- python train.py
kubectl rollout restart deployment/predictive-scaling-engine -n greenscale
```

### Automated (CronJob)

Deploy the retraining CronJob:

```bash
kubectl apply -f ../../deploy/k8s/predictive-retrain-cronjob.yaml
```

## Authors

CSC3104 Group 11 - GreenScale Project