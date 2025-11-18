# Power Management Service - Technical Service Documentation

## Service Overview

**Service Name:** Power Management Service (PMS)
**Type:** REST API
**Language:** Python 3.11+
**Framework:** FastAPI
**Port:** 8000 (HTTP)
**Namespace:** `greenscale`

### Purpose
Provides an IPMI/BMC abstraction layer for node power management. Maintains node metadata and power state in etcd, and interfaces with vmEngine for actual VM power control.

### Core Responsibilities
- Register nodes with hardware specifications
- Store and retrieve node metadata from etcd
- Track node power state (running/stopped)
- Power on/off nodes via vmEngine
- Periodically sync VM states with etcd
- Expose health check and metrics endpoints

---

## System Architecture

### Service Dependencies

**Outbound:**
1. **etcd** (Required) - Node metadata and state storage
2. **vmEngine** (Required) - VM power control operations

**Inbound:**
- Consolidation Engine (REST) - Power control commands
- Control Panel (REST) - Manual power operations
- Decision Engine (indirect via etcd) - Node metadata queries

---

## REST API Reference

### Health

**`GET /health`**
```json
{
  "status": "healthy",
  "etcd_connected": true
}
```

### Node Management

**`POST /nodes`** - Register node
```json
Request: {
  "node_id": "k3s-agent1",
  "multipass_vm_name": "k3s-agent1",
  "ipmi_address": "192.168.1.101",
  "zone": "zone-a",
  "location": "US",
  "hvac_zone": "hvac-zone-1",
  "hardware": {
    "cpu_cores": 2,
    "memory_gb": 4,
    "disk_gb": 20,
    "power_draw_idle_watts": 45,
    "power_draw_max_watts": 95,
    "boot_time_seconds": 30
  }
}
Response: NodeInfo (201 Created)
```

**`GET /nodes`** - List all nodes

**`GET /nodes/{node_id}`** - Get node details

**`DELETE /nodes/{node_id}`** - Unregister node

### Power Control

**`POST /nodes/{node_id}/power-on`**
```json
{
  "node_id": "k3s-agent1",
  "action": "power-on",
  "status": "success",
  "message": "Node powered on (simulated boot: 30s)",
  "simulated_delay_seconds": 30,
  "new_state": "running"
}
```

**`POST /nodes/{node_id}/power-off`**
```json
{
  "node_id": "k3s-agent1",
  "action": "power-off",
  "status": "success",
  "message": "Node powered off (simulated shutdown: 10s)",
  "simulated_delay_seconds": 10,
  "new_state": "stopped"
}
```

---

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `PORT` | `8000` | HTTP port |
| `ETCD_ENDPOINTS` | `etcd.datastore.svc.cluster.local:2379` | etcd connection |
| `SIMULATE_BOOT_TIME` | `30` | Boot delay (seconds) |
| `SIMULATE_SHUTDOWN_TIME` | `10` | Shutdown delay (seconds) |
| `SYNC_ENABLED` | `true` | Enable VM state sync |
| `SYNC_INTERVAL_SECONDS` | `3` | Sync frequency |

---

## etcd Storage Structure

```
/greenscale/nodes/{node_id}/metadata  → NodeMetadata JSON
/greenscale/nodes/{node_id}/state     → NodeState JSON
```

**NodeMetadata:**
- node_id, multipass_vm_name, ipmi_address
- zone, location, hvac_zone
- hardware specs (CPU, memory, power)

**NodeState:**
- power_state: "running" | "stopped"
- last_state_change: ISO timestamp
- boot_count: integer

---

## Background Tasks

**VM State Sync (every 3s):**
1. Query vmEngine for all VM states
2. Compare with etcd state
3. Update etcd if mismatches detected
4. Log state changes

---

## Prometheus Metrics

- `pms_actions_total{action, status}` - Power action counter

---

## Related Documentation

- **README:** `pkg/power_management_service/README.md`
- **vmEngine:** `pkg/vmengine/README.md`
- **Decision Engine:** `pkg/decision_engine/SERVICE_DOCUMENTATION.md`
