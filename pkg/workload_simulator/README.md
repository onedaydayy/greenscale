# GreenScale Workload Simulator

FastAPI service that generates controllable CPU/memory stress to demonstrate consolidation and energy-aware scheduling.

## Features

- **Three stress levels**: light (30-50% CPU), medium (60-80% CPU), heavy (90-100% CPU)
- **Targeted execution**: Deploy stress tests to specific nodes
- **Kubernetes Jobs**: Uses stress-ng container for realistic workload simulation
- **Auto-cleanup**: Jobs are automatically removed 5 minutes after completion
- **Prometheus metrics**: Track active jobs and job creation rate

## API Endpoints

### POST /stress/start
Start a stress test on a target node.

**Request:**
```json
{
  "intensity": "heavy",
  "duration_seconds": 300,
  "target_node": "k3s-client-1"
}
```

**Response:**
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

### GET /stress/status/{job_id}
Get status of a running or completed stress test.

**Response:**
```json
{
  "job_id": "stress-heavy-1700000000",
  "status": "running",
  "intensity": "heavy",
  "target_node": "k3s-client-1",
  "duration_seconds": 300,
  "start_time": "2025-11-15T10:30:00Z",
  "elapsed_seconds": 45
}
```

### POST /stress/stop/{job_id}
Stop a running stress test.

**Response:**
```json
{
  "job_id": "stress-heavy-1700000000",
  "status": "stopped",
  "message": "Stress test stopped"
}
```

### GET /stress/list
List all stress test jobs.

**Response:**
```json
[
  {
    "job_id": "stress-heavy-1700000000",
    "status": "running",
    "intensity": "heavy",
    "target_node": "k3s-client-1",
    ...
  }
]
```

## Stress Levels

Optimized for 2GB customer nodes (k3s-client-1, k3s-client-2):

| Level  | CPU Cores | CPU Load | Memory | Use Case |
|--------|-----------|----------|--------|----------|
| light  | 1         | 40%      | 400MB  | Baseline testing (20% of 2GB) |
| medium | 1         | 70%      | 600MB  | Moderate load simulation (30% of 2GB) |
| heavy  | 2         | 95%      | 800MB  | Consolidation trigger (40% of 2GB) |

## Prometheus Metrics

- `workload_simulator_jobs_total{intensity, status}` - Total jobs created
- `workload_simulator_active_jobs` - Currently active jobs

## Local Development

```bash
# Install dependencies
pip install -r requirements.txt

# Run service
python main.py
```

Service runs on port 8100 by default (override with `PORT` env var).

## Kubernetes Deployment

The service requires permissions to create/delete Jobs:
- ServiceAccount with ClusterRole for `batch` resources
- Access to target namespace (default: `default`)

See `deploy/k8s/k8s-greenscale.yaml` for deployment manifest.

## Example Usage

```bash
# Start heavy stress test on k3s-client-1
curl -X POST http://localhost:8100/stress/start \
  -H "Content-Type: application/json" \
  -d '{
    "intensity": "heavy",
    "duration_seconds": 300,
    "target_node": "k3s-client-1"
  }'

# Check job status
curl http://localhost:8100/stress/status/stress-heavy-1700000000

# List all jobs
curl http://localhost:8100/stress/list

# Stop job
curl -X POST http://localhost:8100/stress/stop/stress-heavy-1700000000
```
