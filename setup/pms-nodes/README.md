# Power Management Service - Node Initialization

This directory contains the initialization script for registering k3s cluster nodes with the GreenScale Power Management Service (PMS).

## Overview

The `init_nodes.py` script registers the three-node k3s cluster (k3s-master, k3s-agent1, k3s-agent2) with the Power Management Service. Each node is configured with:

- **Hardware specifications** (CPU cores, RAM, disk, power draw)
- **Zone assignment** (datacenter-a, datacenter-b)
- **HVAC zone mapping** (for thermal-aware scheduling)
- **Location** (for carbon intensity queries)
- **Multipass VM name** (for potential VM-level power control)

## Prerequisites

- GreenScale cluster deployed (power-management-service running in `greenscale` namespace)
- Python 3.11+ installed locally
- `kubectl` configured with k3s-kubeconfig.yaml
- HVAC zones initialized in etcd (see `setup/hvac-zones/`)

## Node Configurations

The script registers 3 nodes matching the SETUP.md cluster specification:

| Node ID | VM Name | Cores | RAM | Power (W) | Zone | HVAC Zone |
|---------|---------|-------|-----|-----------|------|-----------|
| k3s-master | k3s-master | 2 | 2 GB | 50 | datacenter-a | datacenter-a-cold-aisle |
| k3s-agent1 | k3s-agent1 | 1 | 1 GB | 25 | datacenter-b | datacenter-b-zone-1 |
| k3s-agent2 | k3s-agent2 | 4 | 4 GB | 80 | datacenter-b | datacenter-b-zone-2 |

These configurations create a **heterogeneous cluster** to simulate real-world scenarios:
- **k3s-master**: Control plane, moderate resources
- **k3s-agent1**: Low-power worker (energy-efficient)
- **k3s-agent2**: High-performance worker (more cores, higher power draw)

All nodes use location code `SG` (Singapore) for carbon intensity queries.

## Installation & Execution

### Step 1: Install Dependencies

```bash
cd setup/pms-nodes
pip install -r requirements.txt
```

### Step 2: Port-Forward Power Management Service

In a separate terminal, forward the PMS service port:

```bash
kubectl --kubeconfig ../../k3s-kubeconfig.yaml -n greenscale port-forward svc/power-management-service 8080:8000
```

Keep this terminal open while running the init script.

### Step 3: Run the Initialization Script

In your original terminal:

```bash
python3 init_nodes.py --pms-url http://localhost:8080 --verbose
```

### Expected Output

```
[INFO] Connecting to PMS at http://localhost:8080...
[INFO] ✓ PMS is healthy (etcd: connected)
[INFO] Initializing 3 nodes...
[INFO]   ✓ Registered node: k3s-master (2 cores, 2 GB RAM, 50W, zone: datacenter-a-cold-aisle)
[INFO]   ✓ Registered node: k3s-agent1 (1 cores, 1 GB RAM, 25W, zone: datacenter-b-zone-1)
[INFO]   ✓ Registered node: k3s-agent2 (4 cores, 4 GB RAM, 80W, zone: datacenter-b-zone-2)
[INFO] Successfully registered 3/3 nodes
[INFO] Verifying registered nodes...
[INFO] Found 3 registered nodes:
[INFO]   ✓ k3s-master: 2C/2GB, 50W, state: stopped, zone: datacenter-a-cold-aisle
[INFO]   ✓ k3s-agent1: 1C/1GB, 25W, state: stopped, zone: datacenter-b-zone-1
[INFO]   ✓ k3s-agent2: 4C/4GB, 80W, state: stopped, zone: datacenter-b-zone-2
[INFO] ✓ Node initialization complete!
```

## Command-Line Options

- `--pms-url <URL>` - Power Management Service URL (default: `http://localhost:8080`)
- `--clear-existing` - Delete all existing nodes before initializing (use with caution)
- `--verbose` - Enable detailed debug logging
- `--timeout <seconds>` - HTTP request timeout (default: 10)

## Reinitializing Nodes

To clear and reinitialize all nodes:

```bash
python3 init_nodes.py --pms-url http://localhost:8080 --clear-existing --verbose
```

**Warning:** This will delete all registered nodes and their state history!

## Customizing Node Configurations

To modify node configurations, edit the `SAMPLE_NODES` list in `init_nodes.py`:

```python
SAMPLE_NODES = [
    {
        "node_id": "k3s-master",
        "multipass_vm_name": "k3s-master",
        "ipmi_address": None,  # Set to actual IPMI address if available
        "zone": "datacenter-a",
        "location": "SG",  # Country code for carbon intensity API
        "hvac_zone": "datacenter-a-cold-aisle",  # Must match HVAC zones in etcd
        "hardware": {
            "cpu_cores": 2,
            "memory_gb": 2,
            "disk_gb": 20,
            "power_draw_watts": 50,
            "boot_time_seconds": 30,
        },
    },
    # Add more nodes...
]
```

### Important Fields

- **hvac_zone**: Must match a zone created by `setup/hvac-zones/init_hvac_zones.py`
- **location**: ISO country code for WattTime/ElectricityMaps API (e.g., `US`, `GB`, `SG`, `DE`)
- **power_draw_watts**: Typical power consumption at idle/moderate load
- **boot_time_seconds**: Expected time for node to become ready after power-on

## Troubleshooting

### Connection Refused

If you see `Failed to reach PMS at http://localhost:8080`:
- Ensure the port-forward is running: `ps aux | grep port-forward` (Linux/macOS) or Task Manager (Windows)
- Check that PMS pod is running: `kubectl --kubeconfig ../../k3s-kubeconfig.yaml -n greenscale get pods -l app=power-management-service`
- Verify the pod is healthy: `kubectl --kubeconfig ../../k3s-kubeconfig.yaml -n greenscale logs -l app=power-management-service`

### Health Check Failed

If you see `PMS health check failed`:
- Check etcd connectivity: `kubectl --kubeconfig ../../k3s-kubeconfig.yaml -n datastore get pods`
- View PMS logs: `kubectl --kubeconfig ../../k3s-kubeconfig.yaml -n greenscale logs -l app=power-management-service -f`

### Registration Errors (409 Conflict)

If you see `409 Conflict` errors:
- A node with that `node_id` already exists
- Use `--clear-existing` to remove all nodes first, or
- Manually delete specific nodes via the API: `curl -X DELETE http://localhost:8080/nodes/k3s-master`

### HVAC Zone Validation Errors

If nodes fail to register due to invalid `hvac_zone`:
- Ensure HVAC zones are initialized: `cd ../hvac-zones && python3 init_hvac_zones.py --verbose`
- Check etcd contains the zones: `kubectl --kubeconfig ../../k3s-kubeconfig.yaml -n datastore port-forward svc/etcd 2379:2379` and query with etcdctl

## Verifying Registration

### Via REST API

Check individual node:
```bash
curl http://localhost:8080/nodes/k3s-master | jq
```

List all nodes:
```bash
curl http://localhost:8080/nodes | jq
```

### Via Interactive API Docs

Open Swagger UI in your browser:
```bash
# macOS
open http://localhost:8080/docs

# Linux with xdg-open
xdg-open http://localhost:8080/docs

# Windows PowerShell
Start-Process "http://localhost:8080/docs"
```

## Testing Power Operations

After registration, test power control operations:

```bash
# Power on k3s-agent1 (simulated)
curl -X POST http://localhost:8080/nodes/k3s-agent1/power-on

# Check state after boot delay
curl http://localhost:8080/nodes/k3s-agent1 | jq '.state'

# Power off k3s-agent1
curl -X POST http://localhost:8080/nodes/k3s-agent1/power-off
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

## Integration with Decision Engine

The decision engine queries PMS to determine which nodes are available for scheduling. Node metadata (CPU, RAM, power draw) and dynamic state (running/stopped) influence placement decisions.

### Example Decision Engine Query Flow

1. **Decision engine** receives pod placement request
2. Queries **sustainability_signals** for carbon intensity and thermal data
3. Queries **Prometheus** for node CPU/memory utilization
4. Queries **PMS** (via REST API or shared etcd) for node hardware specs and power state
5. Calculates optimal placement considering:
   - Carbon intensity (prefer low-carbon times)
   - Thermal conditions (prefer cooler zones)
   - Resource availability (CPU/RAM)
   - Power efficiency (watts per compute unit)
   - Node availability (only schedule to running nodes)

### Environment Variable Configuration

Set `DEFAULT_ZONE` in decision engine to match registered HVAC zones:

```yaml
env:
  - name: DEFAULT_ZONE
    value: "datacenter-b-zone-1"
```

## State Persistence

Node registrations are stored in etcd at:
```
/greenscale/nodes/{node_id}/metadata
/greenscale/nodes/{node_id}/state
```

State persists across:
- PMS service restarts
- Pod deletions/recreations
- Kubernetes cluster restarts (as long as etcd data is preserved)

## Next Steps

After initializing nodes:

1. **Monitor nodes**: Port-forward Prometheus and query `pms_nodes_total`, `pms_nodes_running`, `pms_nodes_stopped`
2. **Test scheduling**: Deploy test pods and observe decision engine logs
3. **Simulate power events**: Use the PMS API to power nodes on/off and observe consolidation engine behavior
4. **View metrics**: Access Grafana dashboards showing node power states and energy consumption

## Related Documentation

- `pkg/power_management_service/README.md` - PMS API reference
- `setup/hvac-zones/README.md` - HVAC zone initialization
- `docs/SETUP.md` - Full cluster setup guide
- `deploy/k8s/k8s-greenscale.yaml` - Kubernetes deployment manifest
