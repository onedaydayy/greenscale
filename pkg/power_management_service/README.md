# Power Management Service

The Power Management Service (PMS) is a REST API that provides an IPMI/BMC abstraction layer for node power control. It simulates hardware power management operations and maintains node state in etcd.

## Architecture

- **FastAPI** REST API with automatic OpenAPI documentation
- **etcd** for persistent node state storage
- **Prometheus** metrics export
- **Simulated power operations** (no actual hardware control)

## Features

- Register nodes with hardware specifications
- Power on/off operations with simulated boot/shutdown times
- Query node metadata and current power state
- Persistent state across service restarts
- Prometheus metrics for monitoring

## API Endpoints

### System

- `GET /health` - Health check with etcd connectivity status
- `GET /metrics` - Prometheus metrics
- `GET /docs` - Interactive API documentation (Swagger UI)

### Node Management

- `GET /nodes` - List all registered nodes
- `GET /nodes/{node_id}` - Get specific node details
- `POST /nodes` - Register a new node
- `DELETE /nodes/{node_id}` - Unregister a node

### Power Control

- `POST /nodes/{node_id}/power-on` - Power on a node
- `POST /nodes/{node_id}/power-off` - Power off a node

## Configuration

Environment variables:

- `PORT` - HTTP port (default: 8000)
- `ETCD_ENDPOINTS` - etcd connection string (default: `etcd.datastore.svc.cluster.local:2379`)
- `SIMULATE_BOOT_TIME` - Simulated boot delay in seconds (default: 30)
- `SIMULATE_SHUTDOWN_TIME` - Simulated shutdown delay in seconds (default: 10)

## Local Development

```bash
# Install dependencies
pip install -r requirements.txt

# Run with FastAPI dev server (with auto-reload)
fastapi dev main.py

# Or run with uvicorn directly
uvicorn main:app --reload --port 8000
```

## Testing

### Prerequisites

Port-forward the service to your local machine:

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale port-forward svc/power-management-service 8080:8000
```

### Quick Health Check

```powershell
# Check service health
curl http://localhost:8080/health

# View interactive API docs
Start-Process "http://localhost:8080/docs"
```

### Register a Node

```powershell
# Register k3s-agent1
$body = @{
    node_id = "k3s-agent1"
    multipass_vm_name = "k3s-agent1"
    ipmi_address = "192.168.1.101"
    zone = "zone-a"
    hardware = @{
        cpu_cores = 2
        memory_gb = 4
        disk_gb = 20
        power_draw_watts = 65
        boot_time_seconds = 25
    }
} | ConvertTo-Json

Invoke-RestMethod -Method Post -Uri "http://localhost:8080/nodes" `
    -ContentType 'application/json' `
    -Body $body | ConvertTo-Json
```

Or with curl:

```bash
curl -X POST "http://localhost:8080/nodes" \
  -H "Content-Type: application/json" \
  -d '{
    "node_id": "k3s-agent1",
    "multipass_vm_name": "k3s-agent1",
    "ipmi_address": "192.168.1.101",
    "zone": "zone-a",
    "hardware": {
      "cpu_cores": 2,
      "memory_gb": 4,
      "disk_gb": 20,
      "power_draw_watts": 65,
      "boot_time_seconds": 25
    }
  }'
```

### Power On a Node

```powershell
# Power on k3s-agent1
Invoke-RestMethod -Method Post -Uri "http://localhost:8080/nodes/k3s-agent1/power-on" | ConvertTo-Json
```

Or with curl:

```bash
curl -X POST "http://localhost:8080/nodes/k3s-agent1/power-on"
```

Expected response:
```json
{
  "node_id": "k3s-agent1",
  "action": "power-on",
  "status": "success",
  "message": "Node powered on successfully (simulated boot time: 25s)",
  "simulated_delay_seconds": 25,
  "new_state": "running"
}
```

### Check Node State

```powershell
# Get node details
Invoke-RestMethod -Uri "http://localhost:8080/nodes/k3s-agent1" | ConvertTo-Json -Depth 5
```

Or with curl:

```bash
curl http://localhost:8080/nodes/k3s-agent1 | jq
```

Expected response:
```json
{
  "node_id": "k3s-agent1",
  "metadata": {
    "node_id": "k3s-agent1",
    "multipass_vm_name": "k3s-agent1",
    "ipmi_address": "192.168.1.101",
    "zone": "zone-a",
    "hardware": {
      "cpu_cores": 2,
      "memory_gb": 4,
      "disk_gb": 20,
      "power_draw_watts": 65,
      "boot_time_seconds": 25
    }
  },
  "state": {
    "power_state": "running",
    "last_state_change": "2025-01-23T10:30:45.123456",
    "boot_count": 1
  }
}
```

### Power Off a Node

```powershell
# Power off k3s-agent1
Invoke-RestMethod -Method Post -Uri "http://localhost:8080/nodes/k3s-agent1/power-off" | ConvertTo-Json
```

Or with curl:

```bash
curl -X POST "http://localhost:8080/nodes/k3s-agent1/power-off"
```

Expected response:
```json
{
  "node_id": "k3s-agent1",
  "action": "power-off",
  "status": "success",
  "message": "Node powered off successfully (simulated shutdown time: 10s)",
  "simulated_delay_seconds": 10,
  "new_state": "stopped"
}
```



### List All Nodes

```powershell
# Get all registered nodes
Invoke-RestMethod -Uri "http://localhost:8080/nodes" | ConvertTo-Json -Depth 5
```

Or with curl:

```bash
curl http://localhost:8080/nodes | jq
```

### View Prometheus Metrics

```powershell
# Get all metrics
curl http://localhost:8080/metrics

# Filter for PMS-specific metrics
curl http://localhost:8080/metrics | Select-String "pms_"
```

Key metrics:
- `pms_actions_total{action, status}` - Counter of power actions
- `pms_nodes_total` - Total registered nodes
- `pms_nodes_running` - Nodes in running state
- `pms_nodes_stopped` - Nodes in stopped state

## State Persistence

Node state is stored in etcd with the following structure:

```
/greenscale/nodes/{node_id}/metadata  # Static hardware specs and zone info
/greenscale/nodes/{node_id}/state     # Dynamic power state and timestamps
```

State persists across:
- Service restarts
- Pod deletions and recreations
- Kubernetes cluster restarts (as long as etcd is preserved)

## Error Handling

The service handles various error cases:

- **409 Conflict** - Attempting to register a node that already exists
- **404 Not Found** - Attempting to operate on a non-existent node
- **500 Internal Server Error** - etcd connection issues or internal errors

Power operations are idempotent:
- Powering on an already-running node returns `status: "skipped"`
- Powering off an already-stopped node returns `status: "skipped"`

## Monitoring

Check service health:

```bash
# Via kubectl
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale get pods -l app=power-management-service
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale logs -l app=power-management-service

# Via health endpoint
curl http://localhost:8080/health
```