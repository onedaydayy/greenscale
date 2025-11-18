# Control Panel - Technical Service Documentation

## Service Overview

**Service Name:** Control Panel
**Type:** REST API / Web Dashboard
**Language:** Python 3.11+
**Framework:** FastAPI
**Port:** 8200 (HTTP)
**Namespace:** `greenscale` (or host machine for demos)

### Purpose
Provides a web-based control panel and REST API for monitoring and controlling the GreenScale cluster. This is NOT a visualization dashboard (Grafana handles that) - it's a control interface for introspection, decision review, and operational control.

### Core Responsibilities
- Display real-time cluster node status (CPU, memory, pods)
- Parse and display recent Decision Engine placement decisions
- Parse and display recent Consolidation Engine events
- Provide controls for stress testing via Workload Simulator
- Trigger manual consolidation
- Manage customer workloads
- Control node power states and taints

---

## System Architecture

### Service Dependencies

**Outbound:**
1. **Kubernetes API** (Required) - Node/pod information, log parsing, workload management
2. **Consolidation Engine (gRPC)** (Optional) - Manual consolidation triggers
3. **Workload Simulator (REST)** (Optional) - Stress test control
4. **Power Management Service (REST)** (Optional) - Node power control

**Inbound:**
- Web browsers (HTTP)
- API clients (REST)

---

## REST API Reference

### Health & System

**`GET /health`**
```json
{
  "status": "healthy",
  "kubernetes": "connected"
}
```

**`GET /`**
- Serves HTML dashboard interface

### Cluster Information

**`GET /api/nodes`**
Returns all cluster nodes with resource usage.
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
    "zone": "zone-a",
    "taints": []
  }
]
```

**`GET /api/pods`**
Returns all pods across all namespaces.

**`GET /api/decisions?limit=20`**
Parse decision-engine logs for recent placement decisions.
```json
[
  {
    "timestamp": "2025-11-15 10:30:45",
    "pod_name": "app-abc123",
    "selected_node": "k3s-agent1",
    "reason": "cost-optimal",
    "details": "carbon: 220.0gCO2/kWh temp: 22.0°C"
  }
]
```

**`GET /api/consolidations?limit=10`**
Parse consolidation-engine logs for recent events.

### Consolidation Control

**`POST /api/consolidation/trigger`**
Triggers manual consolidation via gRPC call to consolidation-engine.
```json
{
  "success": true,
  "message": "Consolidation triggered",
  "affected_nodes": ["k3s-agent1"]
}
```

### Stress Testing

**`POST /api/stress/start`**
Start stress test (forwards to workload_simulator).
```json
Request: {
  "intensity": "heavy",
  "duration_seconds": 300,
  "target_node": "k3s-agent1"
}
Response: {
  "job_id": "stress-...",
  "status": "running"
}
```

**`POST /api/stress/stop/{job_id}`**
**`GET /api/stress/list`**

### Customer Workload Management

**`GET /api/customer/workloads`**
**`POST /api/customer/deploy`**
**`DELETE /api/customer/{pod_name}`**

### Node Management

**`POST /api/nodes/{node_name}/untaint`**
Remove consolidation cooldown taint.

**`POST /api/nodes/{node_name}/power-off`**
Force power off via Power Management Service.

---

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `PORT` | `8200` | HTTP server port |
| `KUBECONFIG` | Auto-detected | Path to kubeconfig |
| `CONSOLIDATION_ENGINE_ADDR` | `localhost:50052` | gRPC address for consolidation-engine |
| `WORKLOAD_SIMULATOR_URL` | `http://localhost:8100` | Workload simulator URL |
| `POWER_MANAGEMENT_SERVICE_URL` | `http://localhost:8080` | PMS URL |

---

## Log Parsing

The control panel uses regex patterns to parse pod logs:

**Decision Engine Patterns:**
- Node selection: `Selected node:\s*(\S+)`
- Carbon: `carbon[=:]?\s*([\d.]+)`
- Temperature: `temp[=:]?\s*([\d.]+)`
- Zone: `zone[=:]?\s*(\S+)`

**Consolidation Engine Patterns:**
- Keywords: `migrat`, `consolidat`, `evacuate`, `power-off`, `power-on`

---

## Deployment

**Local Development:**
```bash
export KUBECONFIG=../../k3s-kubeconfig.yaml
pip install -r requirements.txt
python main.py
```

**Kubernetes:**
Requires RBAC for:
- `pods`: get, list, watch
- `pods/log`: get
- `nodes`: get, list

---

## Related Documentation

- **README:** `pkg/control_panel/README.md`
- **Models:** `pkg/control_panel/models.py`
- **Consolidation Engine:** `pkg/consolidation_engine/README.md`
- **Workload Simulator:** `pkg/workload_simulator/README.md`
