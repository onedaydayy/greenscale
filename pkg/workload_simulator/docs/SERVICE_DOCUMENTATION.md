# Workload Simulator - Technical Documentation

## Service Overview

**Service Name**: Workload Simulator
**Type**: REST API (Testing/Demo Service)
**Language**: Python 3.11+
**Framework**: FastAPI
**HTTP Port**: 8100
**Namespace**: `greenscale`

### Purpose

The Workload Simulator is a **testing and demonstration tool** that generates controllable CPU and memory stress on specific Kubernetes nodes to trigger and validate consolidation, energy-aware scheduling, and power management behaviors.

### Core Responsibilities

1. **Stress Test Creation**: Deploy Kubernetes Jobs with stress-ng workloads
2. **Node Targeting**: Direct workload placement to specific nodes using nodeSelector
3. **Intensity Control**: Provide three stress levels (light, medium, heavy)
4. **Job Management**: Monitor, list, and stop running stress tests
5. **Auto-Cleanup**: Remove completed jobs after 5 minutes (TTL)
6. **Metrics Export**: Track active jobs and job creation rate

---

## System Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    Workload Simulator Service                           │
│                         Port: 8100 (HTTP)                               │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ┌──────────────────────┐        ┌─────────────────────────────┐      │
│  │  FastAPI Server      │        │  KubernetesJobManager       │      │
│  │  (main.py)           │ ────▶  │  (k8s_manager.py)           │      │
│  │  ▪ /stress/start     │        │  ▪ create_stress_job()      │      │
│  │  ▪ /stress/status    │        │  ▪ get_job_status()         │      │
│  │  ▪ /stress/stop      │        │  ▪ delete_job()             │      │
│  │  ▪ /stress/list      │        │  ▪ list_jobs()              │      │
│  └──────────────────────┘        └────────────┬────────────────┘      │
│                                               │                         │
│                                               │ Kubernetes API          │
│                                               ▼                         │
│                                  ┌────────────────────────┐            │
│                                  │  Kubernetes API Server │            │
│                                  │  ▪ Create Job          │            │
│                                  │  ▪ Delete Job          │            │
│                                  │  ▪ Query Job Status    │            │
│                                  └────────────────────────┘            │
│                                               │                         │
│                                               │ Schedule Pod            │
│                                               ▼                         │
│                                  ┌────────────────────────┐            │
│                                  │  Target Node           │            │
│                                  │  (k3s-client-1)        │            │
│                                  │  ▪ stress-ng container │            │
│                                  │  ▪ CPU: 95% load       │            │
│                                  │  ▪ Memory: 800MB       │            │
│                                  └────────────────────────┘            │
└─────────────────────────────────────────────────────────────────────────┘
```

### Communication Patterns

| Direction | Protocol | Endpoint | Purpose |
|-----------|----------|----------|---------|
| **Inbound** | HTTP | `:8100` | REST API for stress test control |
| **Outbound** | Kubernetes API | In-cluster | Create/manage Jobs |

---

## REST API Specifications

### POST /stress/start

Start a stress test on a target node.

**Request Body**:
```json
{
  "intensity": "heavy",
  "duration_seconds": 300,
  "target_node": "k3s-client-1"
}
```

**Request Model**:
- `intensity`: `"light"` | `"medium"` | `"heavy"` (required)
- `duration_seconds`: int, 1-3600 (default: 300)
- `target_node`: string (Kubernetes node name)

**Response**:
```json
{
  "job_id": "stress-heavy-1700000000",
  "status": "running",
  "message": "Stress test started on node k3s-client-1",
  "intensity": "heavy",
  "target_node": "k3s-client-1",
  "duration_seconds": 300
}
```

**HTTP Codes**:
- `200 OK`: Job created successfully
- `400 Bad Request`: Invalid intensity or parameters
- `500 Internal Server Error`: Kubernetes API failure

---

### GET /stress/status/{job_id}

Get status of a specific stress test job.

**Response**:
```json
{
  "job_id": "stress-heavy-1700000000",
  "status": "running",
  "intensity": "heavy",
  "target_node": "k3s-client-1",
  "duration_seconds": 300,
  "start_time": "2025-11-18T10:30:00Z",
  "completion_time": null,
  "elapsed_seconds": 45
}
```

**Status Values**:
- `running`: Job is actively executing
- `completed`: Job finished successfully
- `failed`: Job failed
- `unknown`: Job not found

---

### POST /stress/stop/{job_id}

Stop a running stress test job.

**Response**:
```json
{
  "job_id": "stress-heavy-1700000000",
  "status": "stopped",
  "message": "Stress test stopped"
}
```

---

### GET /stress/list

List all stress test jobs.

**Response**:
```json
[
  {
    "job_id": "stress-heavy-1700000000",
    "status": "running",
    "intensity": "heavy",
    "target_node": "k3s-client-1",
    "duration_seconds": 300,
    "start_time": "2025-11-18T10:30:00Z",
    "elapsed_seconds": 120
  },
  {
    "job_id": "stress-light-1700000100",
    "status": "completed",
    "intensity": "light",
    "target_node": "k3s-client-2",
    "duration_seconds": 180,
    "start_time": "2025-11-18T10:25:00Z",
    "completion_time": "2025-11-18T10:28:00Z"
  }
]
```

---

### GET /health

Service health check.

**Response**:
```json
{
  "status": "healthy",
  "kubernetes": "connected"
}
```

---

### GET /metrics

Prometheus metrics endpoint (text format).

---

## Stress Levels

Optimized for 2GB customer nodes (k3s-client-1, k3s-client-2):

| Level | CPU Cores | CPU Load | Memory | Use Case |
|-------|-----------|----------|--------|----------|
| **light** | 1 | 40% | 400MB | Baseline testing (20% of 2GB node) |
| **medium** | 1 | 70% | 600MB | Moderate load (30% of 2GB node) |
| **heavy** | 2 | 95% | 800MB | Trigger consolidation (40% of 2GB node) |

### Implementation Details

Stress tests use the `stress-ng` container with the following parameters:

**Light**:
```bash
stress-ng --cpu 1 --cpu-load 40 --vm 1 --vm-bytes 400M --timeout 300s
```

**Medium**:
```bash
stress-ng --cpu 1 --cpu-load 70 --vm 1 --vm-bytes 600M --timeout 300s
```

**Heavy**:
```bash
stress-ng --cpu 2 --cpu-load 95 --vm 1 --vm-bytes 800M --timeout 300s
```

---

## Configuration

### Environment Variables

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `PORT` | int | `8100` | HTTP server port |
| `TARGET_NAMESPACE` | string | `default` | Namespace for stress test Jobs |
| `JOB_TTL_SECONDS` | int | `300` | Time to keep completed Jobs (5 minutes) |

### Kubernetes RBAC

Required permissions:

```yaml
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRole
metadata:
  name: workload-simulator-role
rules:
- apiGroups: ["batch"]
  resources: ["jobs"]
  verbs: ["create", "get", "list", "delete"]
- apiGroups: [""]
  resources: ["pods"]
  verbs: ["get", "list"]
```

---

## Kubernetes Job Template

Example Job created by the simulator:

```yaml
apiVersion: batch/v1
kind: Job
metadata:
  name: stress-heavy-1700000000
  namespace: default
spec:
  ttlSecondsAfterFinished: 300  # Auto-cleanup after 5 minutes
  template:
    metadata:
      labels:
        app: stress-test
        intensity: heavy
    spec:
      restartPolicy: Never
      nodeSelector:
        kubernetes.io/hostname: k3s-client-1  # Target node
      containers:
      - name: stress
        image: alexeiled/stress-ng:latest
        args:
        - "--cpu"
        - "2"
        - "--cpu-load"
        - "95"
        - "--vm"
        - "1"
        - "--vm-bytes"
        - "800M"
        - "--timeout"
        - "300s"
        resources:
          requests:
            cpu: "2"
            memory: "800Mi"
          limits:
            cpu: "2"
            memory: "800Mi"
```

---

## Prometheus Metrics

### Exposed Metrics

Available at `:8100/metrics`:

```prometheus
# Total stress test jobs created
workload_simulator_jobs_total{intensity="light",status="created"} 12
workload_simulator_jobs_total{intensity="medium",status="created"} 8
workload_simulator_jobs_total{intensity="heavy",status="created"} 5

# Currently active stress test jobs
workload_simulator_active_jobs 3
```

### Useful PromQL Queries

**Active stress tests**:
```promql
workload_simulator_active_jobs
```

**Job creation rate**:
```promql
rate(workload_simulator_jobs_total[5m])
```

**Jobs by intensity**:
```promql
sum(workload_simulator_jobs_total) by (intensity)
```

---

## Deployment

### Kubernetes Deployment

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: workload-simulator
  namespace: greenscale
spec:
  replicas: 1
  selector:
    matchLabels:
      app: workload-simulator
  template:
    metadata:
      labels:
        app: workload-simulator
    spec:
      serviceAccountName: workload-simulator-sa
      containers:
      - name: workload-simulator
        image: greenscale/workload-simulator:dev
        ports:
        - containerPort: 8100
          name: http
        env:
        - name: PORT
          value: "8100"
        - name: TARGET_NAMESPACE
          value: "default"
        - name: JOB_TTL_SECONDS
          value: "300"
        resources:
          requests:
            memory: "64Mi"
            cpu: "50m"
          limits:
            memory: "128Mi"
            cpu: "200m"
---
apiVersion: v1
kind: Service
metadata:
  name: workload-simulator
  namespace: greenscale
spec:
  selector:
    app: workload-simulator
  ports:
  - name: http
    port: 8100
    targetPort: 8100
```

---

## Testing

### Manual Testing

```bash
# Port-forward service
kubectl -n greenscale port-forward svc/workload-simulator 8100:8100

# Start heavy stress test
curl -X POST http://localhost:8100/stress/start \
  -H "Content-Type: application/json" \
  -d '{
    "intensity": "heavy",
    "duration_seconds": 180,
    "target_node": "k3s-client-1"
  }'

# Response:
{
  "job_id": "stress-heavy-1732012345",
  "status": "running",
  "message": "Stress test started on node k3s-client-1",
  "intensity": "heavy",
  "target_node": "k3s-client-1",
  "duration_seconds": 180
}

# Check status
curl http://localhost:8100/stress/status/stress-heavy-1732012345

# List all jobs
curl http://localhost:8100/stress/list

# Stop job early
curl -X POST http://localhost:8100/stress/stop/stress-heavy-1732012345
```

### Automated Testing

```bash
# Run test suite
cd pkg/workload_simulator
python test_simulator.py
```

---

## Use Cases

### 1. Trigger Consolidation

```bash
# Create heavy load on k3s-client-1 to trigger consolidation
curl -X POST http://localhost:8100/stress/start \
  -H "Content-Type: application/json" \
  -d '{
    "intensity": "heavy",
    "duration_seconds": 600,
    "target_node": "k3s-client-1"
  }'

# Wait for consolidation engine to detect underutilization on k3s-client-2
# Consolidation engine should evacuate k3s-client-2 and power it down
```

### 2. Test Energy-Aware Scheduling

```bash
# Start light load on multiple nodes
for node in k3s-client-1 k3s-client-2; do
  curl -X POST http://localhost:8100/stress/start \
    -H "Content-Type: application/json" \
    -d "{
      \"intensity\": \"light\",
      \"duration_seconds\": 300,
      \"target_node\": \"$node\"
    }"
done

# Deploy new workload - Decision Engine should choose node with lower power cost
```

### 3. Validate Power Monitoring

```bash
# Create controlled load and verify power metrics increase
curl -X POST http://localhost:8100/stress/start \
  -H "Content-Type: application/json" \
  -d '{
    "intensity": "heavy",
    "duration_seconds": 300,
    "target_node": "k3s-client-1"
  }'

# Query Prometheus for power consumption
curl 'http://prometheus:9090/api/v1/query?query=greenscale_node_power_consumption_watts{node_id="k3s-client-1"}'

# Should see power increase from ~50W to ~75W
```

---

## Troubleshooting

### Jobs Not Creating

**Error**: `/stress/start` returns 500 Internal Server Error

**Diagnosis**:
```bash
# Check service logs
kubectl -n greenscale logs -l app=workload-simulator

# Check RBAC permissions
kubectl auth can-i create jobs --as=system:serviceaccount:greenscale:workload-simulator-sa
```

**Solution**:
- Verify ServiceAccount has correct ClusterRole binding
- Check Kubernetes API server connectivity

---

### Jobs Not Running on Target Node

**Error**: Jobs created but pod scheduled on wrong node

**Diagnosis**:
```bash
# Check job/pod details
kubectl get job stress-heavy-1732012345 -o yaml
kubectl get pods -l job-name=stress-heavy-1732012345 -o wide
```

**Common Causes**:
1. Target node doesn't exist or is NotReady
2. Node has taints preventing scheduling
3. Insufficient resources on target node

**Solution**:
- Verify node exists: `kubectl get nodes`
- Check node status: `kubectl describe node k3s-client-1`
- Ensure node has enough capacity for stress test resources

---

### Jobs Not Auto-Cleaning

**Error**: Completed jobs remain after 5+ minutes

**Diagnosis**:
```bash
# Check TTL controller
kubectl get jobs -o yaml | grep ttlSecondsAfterFinished

# Verify Kubernetes version supports TTL (1.21+)
kubectl version
```

**Solution**:
- Ensure `ttlSecondsAfterFinished` is set in Job spec
- Manually clean old jobs: `kubectl delete job stress-*`

---

## Related Documentation

- **Main README**: `pkg/workload_simulator/README.md`
- **Consolidation Engine**: `pkg/consolidation_engine/README.md`
- **Decision Engine**: `pkg/decision_engine/README.md`
- **stress-ng Documentation**: https://wiki.ubuntu.com/Kernel/Reference/stress-ng
