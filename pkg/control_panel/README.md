## GreenScale Control Panel

**Standalone demo dashboard** for introspecting the GreenScale cluster from the host machine. This is **not** a visualization dashboard (Grafana handles that) - it's a control panel showing decisions made and providing operational controls.

**Deployment Model**: Runs on the **host machine** (outside the cluster), not as a Kubernetes service. This makes it easier to use for demos and development.

## Features

- **Node Status Table**: Shows all cluster nodes with CPU, memory, pod counts, and zone assignments
- **Decision Log Viewer**: Parses decision-engine pod logs to show recent placement decisions
- **Consolidation Event Viewer**: Parses consolidation-engine pod logs to show migration/evacuation events
- **Stress Test Control**: Start stress tests on specific nodes via workload_simulator
- **Auto-refresh**: Dashboard updates every 30 seconds
- **Grafana Integration**: Direct link to Grafana for power/metrics visualization

## API Endpoints

### GET /
Serves the main dashboard HTML interface.

### GET /health
Health check endpoint.

**Response:**
```json
{
  "status": "healthy",
  "kubernetes": "connected"
}
```

### GET /api/nodes
List all cluster nodes with resource usage.

**Response:**
```json
[
  {
    "node_name": "k3s-master",
    "cpu_cores": 2,
    "cpu_used": 0.5,
    "memory_total_gb": 2.0,
    "memory_used_gb": 1.2,
    "pod_count": 3,
    "status": "Ready",
    "zone": "zone-a"
  }
]
```

### GET /api/decisions?limit=20
Parse decision-engine logs and return recent placement decisions.

**Response:**
```json
[
  {
    "timestamp": "2025-11-15 10:30:45",
    "pod_name": "app-abc123",
    "selected_node": "k3s-agent1",
    "reason": "cost-optimal",
    "details": "carbon: 220.0gCO2/kWh temp: 22.0°C zone: zone-b"
  }
]
```

### GET /api/consolidations?limit=10
Parse consolidation-engine logs and return recent events.

**Response:**
```json
[
  {
    "timestamp": "2025-11-15 10:25:00",
    "action": "migration",
    "details": "Migrating pods from k3s-client-1 to k3s-agent1",
    "nodes_affected": 2,
    "pods_moved": 3
  }
]
```

### POST /api/stress/start
Start a stress test (proxies to workload_simulator).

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
  "message": "Stress test started on node k3s-client-1"
}
```

## Log Parsing Strategy

The control panel uses **regex-based parsing** of pod logs to extract structured data:

### Decision Logs
Looks for patterns like:
- `"Selected node: k3s-agent1 (cost-optimal, zone=zone-b, temp=22.0°C, carbon=250.0gCO2/kWh)"`

Regex patterns:
- Node selection: `Selected node:\s*(\S+)`
- Carbon intensity: `carbon[=:]?\s*([\d.]+)`
- Temperature: `temp[=:]?\s*([\d.]+)`
- Zone: `zone[=:]?\s*(\S+)`

### Consolidation Logs
Looks for patterns like:
- `"Migrating pods from k3s-client-1 to k3s-agent1"`
- `"Consolidation triggered: low utilization on k3s-client-1"`

Keywords: `migrat`, `consolidat`, `evacuate`, `power-off`, `power-on`

## Environment Variables

- `PORT`: HTTP port (default: 8200)
- `WORKLOAD_SIMULATOR_URL`: Workload simulator endpoint (default: `http://workload-simulator.default.svc.cluster.local:8100`)

## Quick Start (Standalone Mode)

The control panel is designed to run on your **host machine** (outside the cluster) for easy development and demos.

### First-time Setup

Run the setup script to prepare your environment:

```bash
./setup.sh
```

This will:
- ✅ Create Python virtual environment
- ✅ Compile gRPC proto files (for consolidation engine communication)
- ✅ Install all Python dependencies

### Running the Control Panel

```bash
./run.sh
```

This will:
- Start port-forwards for workload-simulator and consolidation-engine
- Launch the control panel web server
- Open dashboard at http://localhost:8200

Press `Ctrl+C` to stop.

## Local Development

For manual setup (without `setup.sh`):

```bash
# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Compile proto files
cd ../consolidation_engine
python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. consolidation_engine.proto
cd ../control_panel

# Run service (requires kubeconfig access to k8s cluster)
export KUBECONFIG=../../k3s-kubeconfig.yaml
python main.py
```

Service runs on port 8200. Open http://localhost:8200 in browser.

## Kubernetes Deployment

The service requires RBAC permissions to:
- List/watch pods (for node usage calculation)
- List nodes (for cluster status)
- Read pod logs (for decision/consolidation parsing)

See `deploy/k8s/k8s-greenscale.yaml` for deployment manifest with proper ServiceAccount and ClusterRole.

## Dashboard Features

### Node Status Panel
- Real-time CPU/memory usage per node
- Pod count per node
- Node status (Ready/NotReady)
- HVAC zone assignment

### Decision Log
- Last 20 placement decisions from decision-engine
- Shows which pod was placed on which node and why
- Displays carbon intensity, temperature, zone info

### Consolidation Events
- Last 10 consolidation actions
- Shows migrations, evacuations, power state changes
- Displays number of pods moved

### Control Panel
- **Start Stress Test**: Opens modal to configure and launch stress-ng jobs
- **View Grafana**: Direct link to Grafana for power consumption graphs
- **Refresh All**: Manual refresh button (auto-refresh every 30s)

## Design Philosophy

**NOT a visualization dashboard** - The control panel is for **introspection and control**, not visualization:
- ✅ Shows **decisions made** by the decision engine
- ✅ Shows **actions taken** by the consolidation engine
- ✅ Provides **control buttons** for operations
- ✅ Links to **Grafana for metrics/graphs**
- ❌ Does NOT duplicate power consumption graphs
- ❌ Does NOT show real-time metrics charts

Grafana is the single source of truth for all visualization (power, CPU, memory, carbon intensity).

## Example Usage

### View Dashboard
```bash
# Port-forward the service
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale port-forward svc/control-panel 8200:8200

# Open in browser
open http://localhost:8200
```

### Start Stress Test via API
```bash
curl -X POST http://localhost:8200/api/stress/start \
  -H "Content-Type: application/json" \
  -d '{
    "intensity": "heavy",
    "duration_seconds": 300,
    "target_node": "k3s-client-1"
  }'
```

### Check Decision Logs
```bash
curl http://localhost:8200/api/decisions?limit=5 | jq
```

### Check Consolidation Events
```bash
curl http://localhost:8200/api/consolidations?limit=5 | jq
```
