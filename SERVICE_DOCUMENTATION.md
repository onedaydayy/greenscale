# GreenScale: Technical Documentation & Architecture Guide

> **Comprehensive technical reference for system architecture, data flows, API specifications, and detailed service documentation**

This document provides in-depth technical information for developers, operators, and researchers working with GreenScale. For a general overview and quick start guide, see the [main README](new_readme.md).

---

## 📋 Table of Contents

1. [System Architecture](#system-architecture)
2. [Backend Data Flows](#backend-data-flows)
3. [Service Documentation](#service-documentation)
   - [Decision Engine](#1-decision-engine)
   - [Consolidation Engine](#2-consolidation-engine)
   - [Predictive Scaling Engine](#3-predictive-scaling-engine)
   - [Sustainability Signals Service](#4-sustainability-signals-service)
   - [Power Management Service](#5-power-management-service)
   - [Power Monitor](#6-power-monitor)
   - [BMS Data Feeder](#7-bms-data-feeder)
   - [Workload Simulator](#8-workload-simulator)
   - [Control Panel](#9-control-panel)
   - [vmEngine](#10-vmengine)
   - [GreenScale Controller](#11-greenscale-controller)
4. [Configuration Reference](#configuration-reference)
5. [Data Schema](#data-schema)
6. [Deployment Guide](#deployment-guide)
7. [Testing](#testing)
8. [Troubleshooting](#troubleshooting)

---

## System Architecture

### Complete System Architecture

```
┌──────────────────────────────────────────────────────────────────────┐
│                      External Data Sources                           │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐              │
│  │  WattTime    │  │  Multipass   │  │  Kubernetes  │              │
│  │  MOER API    │  │  Hypervisor  │  │  API Server  │              │
│  │ (Carbon)     │  │ (VMs)        │  │ (Pods/Nodes) │              │
│  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘              │
└─────────┼──────────────────┼──────────────────┼────────────────────┘
          │                  │                  │
          ▼                  ▼                  ▼
┌──────────────────────────────────────────────────────────────────────┐
│                        GreenScale Platform                           │
│                                                                      │
│  ┌────────────────────────────────────────────────────────────────┐ │
│  │                   Infrastructure Layer                         │ │
│  │  ┌──────────┐   ┌────────────┐   ┌────────────┐              │ │
│  │  │   etcd   │   │ Prometheus │   │  Grafana   │              │ │
│  │  │ DataStore│◄──│ Monitoring │◄──│ Dashboards │              │ │
│  │  └────┬─────┘   └─────┬──────┘   └────────────┘              │ │
│  └───────┼───────────────┼─────────────────────────────────────────┘ │
│          │               │ Scrapes (30s)                           │
│  ┌───────▼───────────────▼─────────────────────────────────────────┐ │
│  │              Data Aggregation Layer                            │ │
│  │  ┌─────────────────────────────┐  ┌─────────────────────────┐ │ │
│  │  │ Sustainability Signals      │  │  BMS Data Feeder        │ │ │
│  │  │ (gRPC:50053, Metrics:9000)  │  │  (Metrics:9002)         │ │ │
│  │  │ - Carbon Provider (WattTime)│  │  - HVAC Zone Sim        │ │ │
│  │  │ - Thermal Provider (etcd)   │  │  - 4 Zones              │ │ │
│  │  └──────────┬──────────────────┘  └────────┬────────────────┘ │ │
│  └─────────────┼─────────────────────────────┼────────────────────┘ │
│                │                              │                    │
│  ┌─────────────▼──────────────────────────────▼──────────────────┐ │
│  │                     Decision Layer                            │ │
│  │  ┌────────────────────────────────────────────────────────┐   │ │
│  │  │  Decision Engine (gRPC:50051, Metrics:9000)            │   │ │
│  │  │  - Multi-factor cost function                          │   │ │
│  │  │  - Node metadata (etcd) + K8s API (capacity)           │   │ │
│  │  │  - Sustainability data per node                        │   │ │
│  │  └──────────────────┬─────────────────────────────────────┘   │ │
│  └─────────────────────┼───────────────────────────────────────────┘ │
│                        │                                           │
│  ┌─────────────────────▼───────────────────────────────────────┐ │
│  │                Orchestration Layer                          │ │
│  │  ┌──────────────────────────────────────────────────────┐   │ │
│  │  │  GreenScale Controller (Metrics:9000)                │   │ │
│  │  │  - Kopf-based operator                               │   │ │
│  │  │  - Watches Pod events                                │   │ │
│  │  │  - Power-on nodes if needed                          │   │ │
│  │  │  - Binds pods to nodes                               │   │ │
│  │  └──────────────────────────────────────────────────────┘   │ │
│  └──────────────────────────────────────────────────────────────┘ │
│                                                                  │
│  ┌──────────────────────────────────────────────────────────────┐ │
│  │                 Optimization Layer                           │ │
│  │  ┌──────────────────────────────────────────────────────┐   │ │
│  │  │  Consolidation Engine (gRPC:50052, Metrics:9000)     │   │ │
│  │  │  - Periodic analysis (300s default)                  │   │ │
│  │  │  - ML prediction integration                         │   │ │
│  │  │  - Capacity feasibility checks                       │   │ │
│  │  │  - Pod migration + node power-down                   │   │ │
│  │  └──────────────────────────────────────────────────────┘   │ │
│  │  ┌──────────────────────────────────────────────────────┐   │ │
│  │  │  Predictive Scaling (gRPC:50054, Metrics:9004)       │   │ │
│  │  │  - Random Forest + LSTM hybrid                       │   │ │
│  │  │  - 10-min historical features                        │   │ │
│  │  │  - Action: scale_up/down/maintain                    │   │ │
│  │  └──────────────────────────────────────────────────────┘   │ │
│  └──────────────────────────────────────────────────────────────┘ │
│                                                                  │
│  ┌──────────────────────────────────────────────────────────────┐ │
│  │               Power Management Layer                         │ │
│  │  ┌──────────────────────────────────────────────────────┐   │ │
│  │  │  Power Management Service (REST:8000, Metrics:9000)  │   │ │
│  │  │  - Node registration                                 │   │ │
│  │  │  - Power on/off via vmEngine                         │   │ │
│  │  │  - VM state sync (30s interval)                      │   │ │
│  │  └────────────┬─────────────────────────────────────────┘   │ │
│  │               │ gRPC                                        │ │
│  │  ┌────────────▼─────────────────────────────────────────┐   │ │
│  │  │  Power Monitor (Metrics:9003)                        │   │ │
│  │  │  - Linear power model (idle + cpu + mem)             │   │ │
│  │  │  - Queries Prometheus + etcd                         │   │ │
│  │  │  - Carbon emissions calculation                      │   │ │
│  │  └──────────────────────────────────────────────────────┘   │ │
│  └──────────────────────────────────────────────────────────────┘ │
│                                                                  │
│  ┌──────────────────────────────────────────────────────────────┐ │
│  │                 Management Tools                             │ │
│  │  ┌────────────┐  ┌────────────┐  ┌──────────────┐          │ │
│  │  │ Control    │  │ Workload   │  │ vmEngine     │          │ │
│  │  │ Panel      │  │ Simulator  │  │ (C#)         │          │ │
│  │  │ (REST:8200)│  │(REST:8100) │  │ (gRPC:5209)  │          │ │
│  │  └────────────┘  └────────────┘  └──────┬───────┘          │ │
│  └─────────────────────────────────────────┼──────────────────┘ │
└────────────────────────────────────────────┼────────────────────┘
                                             │
                                      ┌──────▼──────┐
                                      │  Multipass  │
                                      │ Hypervisor  │
                                      └─────────────┘
```

### Service Port Reference

| Service | gRPC Port | Metrics Port | REST Port | Protocol |
|---------|-----------|--------------|-----------|----------|
| **Decision Engine** | 50051 | 9000 | - | gRPC |
| **Consolidation Engine** | 50052 | 9000 | - | gRPC |
| **Predictive Scaling** | 50054 | 9004 | - | gRPC |
| **Sustainability Signals** | 50053 | 9000 | - | gRPC |
| **Power Management** | - | 9000 | 8000 | REST |
| **Power Monitor** | - | 9003 | - | Exporter |
| **BMS Data Feeder** | - | 9002 | - | Exporter |
| **Workload Simulator** | - | 9000 | 8100 | REST |
| **Control Panel** | - | - | 8200 | REST+Web |
| **vmEngine** | 5209 | - | - | gRPC |
| **GreenScale Controller** | - | 9000 | - | Operator |

---

## Backend Data Flows

### 1. Pod Scheduling Flow

**Latency:** ~200-500ms from pod creation to node binding

```
User creates Pod with schedulerName: greenscale-scheduler
  │
  ▼
Kubernetes API Server
  - Creates Pod object (status: Pending, nodeName: null)
  │
  ▼
GreenScale Controller (Kopf)
  - Detects Pod creation event
  - Filters:
    ✓ schedulerName == "greenscale-scheduler"
    ✓ namespace NOT IN {kube-system, monitoring, greenscale, datastore}
    ✓ No nodeName set
    ✓ No nodeSelector/affinity
  │
  ▼
gRPC Call: DecisionEngine.GetOptimalNode()
  Request: {
    namespace, pod_name, labels,
    resource_requests: {"cpu": "500m", "memory": "512Mi"}
  }
  │
  ▼
Decision Engine Processing:
  1. Query etcd: /greenscale/nodes/*/metadata
     → Node hardware specs, zones, HVAC zones

  2. Query Kubernetes API:
     → Node.Status.Allocatable (actual capacity)
     → Sum of pod requests per node (accurate availability)

  3. Query Prometheus (optional):
     → CPU/memory utilization (for cost adjustment)

  4. FOR each node, gRPC to Sustainability Signals:
     → GetCarbonIntensity(location)
     → GetThermalData(hvac_zone)

  5. Calculate cost per node:
     energy_cost = idle_watts + (cpu_fraction × 50W) + (mem_fraction × 20W)
     wakeup_cost = 1000 if stopped else 0
     thermal_cost = temperature_c (15-30°C range)
     renewable_cost = carbon_intensity / 10

     total_cost = (1.0 × energy) + (1.0 × wakeup) + (0.5 × thermal) + (0.5 × renewable)

  6. Select node with minimum total_cost
  │
  ▼
Response: {node_name: "k3s-agent-1", reason: "Lowest cost: 156.8"}
  │
  ▼
Controller checks node power state via PMS GET /nodes/{node_name}
  │
  ├─ If stopped:
  │   POST /nodes/{node_name}/power-on
  │   Wait for node Ready (timeout: 90s, poll: 5s)
  │
  └─ If running:
      Kubernetes API: PATCH /api/v1/namespaces/{ns}/pods/{pod}/binding
      Body: {nodeName: "k3s-agent-1"}
  │
  ▼
(Optional) gRPC: ConsolidationEngine.NotifyPlacement()
  - Records placement timestamp (prevents immediate consolidation)
  │
  ▼
Kubelet on k3s-agent-1
  - Pulls container image
  - Starts container
  - Reports status Running
```

### 2. Consolidation Flow

**Trigger:** Periodic (300s default) or manual

```
Timer fires OR Manual trigger
  │
  ▼
Consolidation Engine Analysis:
  1. Query Kubernetes API:
     - All nodes: capacity, allocatable, pod requests
     - Filter out reserved namespaces: {kube-system, monitoring, greenscale, datastore}

  2. Query Sustainability Signals:
     - Carbon intensity by location
     - Temperature by HVAC zone

  3. Calculate utilization per node:
     cpu_util = sum(pod_cpu_requests) / allocatable_cpu
     mem_util = sum(pod_mem_requests) / allocatable_memory
     avg_util = (cpu_util + mem_util) / 2

  4. Categorize nodes:
     low_util:    avg < 0.50 (50%)
     medium_util: 0.50 ≤ avg < 0.80
     high_util:   avg ≥ 0.80

  5. Determine mode:
     IF carbon_intensity > 200 OR temperature > 28:
       mode = "aggressive"
     ELSE:
       mode = "normal"

  6. gRPC: PredictiveScalingEngine.PredictScaling()
     Response: {action: "scale_down", confidence: 0.85}

     IF action == "scale_up" AND confidence > 0.75:
       ABORT consolidation (demand increasing)

     IF action == "scale_down" AND confidence > 0.80:
       mode = "aggressive" (safe to consolidate)

  7. Select nodes to evacuate:
     Normal mode: 1 low-util node
     Aggressive mode: All low-util customer nodes

  8. Capacity feasibility check (CRITICAL):
     total_cpu_needed = sum(pod_cpu_requests on nodes_to_evacuate)
     total_mem_needed = sum(pod_mem_requests on nodes_to_evacuate)

     FOR each remaining_node:
       available_cpu = allocatable_cpu - current_requests
       available_mem = allocatable_mem - current_requests

     IF ANY remaining_node has (available_cpu × 0.9 > total_cpu_needed AND
                                available_mem × 0.9 > total_mem_needed):
       PROCEED with consolidation
     ELSE:
       ABORT (would cause pod eviction failures)

  9. Execute migration:
     FOR each node_to_evacuate:
       a. Kubernetes API: Cordon node
       b. FOR each pod on node:
          Kubernetes API: Eviction API (respects PDBs)
          Wait for pod Running on new node
       c. Apply cooldown taint:
          kubectl taint node {node} greenscale.io/consolidation-cooldown=true:NoSchedule
          (Prevents re-scheduling within 300s)

  10. Power down evacuated nodes:
      FOR each evacuated_node:
        Wait IDLE_TIME (if configured)
        POST /api/v1/nodes/{node}/power-off → Power Management Service
        → vmEngine.StopVm()

  11. Calculate energy savings:
      power_before = query Prometheus: greenscale_node_power_consumption_watts
      energy_saved_kwh = (power_before × time_running) / 3600000
      cost_saved_usd = energy_saved_kwh × 0.12
      carbon_avoided_gco2 = energy_saved_kwh × carbon_intensity

  12. Update Prometheus metrics:
      consolidation_engine_energy_saved_kwh += energy_saved
      consolidation_engine_cost_saved_usd += cost_saved
      consolidation_engine_nodes_powered_down_total++
```

### 3. Power Monitoring Flow

**Frequency:** Every 30 seconds

```
Power Monitor Loop:
  1. Query etcd: /greenscale/nodes/*/metadata
     → For each node: idle_watts, max_watts, cpu_cores, memory_gb

  2. Query Prometheus:
     PromQL: rate(node_cpu_seconds_total{mode!="idle"}[2m])
     → cpu_utilization_ratio per node

     PromQL: 1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)
     → memory_utilization_ratio per node

  3. Calculate power per node:
     cpu_power_watts = (max_watts - idle_watts) × cpu_utilization
     memory_power_watts = memory_gb × 2.0  # Static 2W per GB
     total_power_watts = idle_watts + cpu_power + memory_power

  4. Calculate energy consumed (since last measurement):
     interval_seconds = 30
     energy_kwh = (total_power_watts × interval_seconds) / 3600000

  5. gRPC: SustainabilitySignals.GetCarbonIntensity(location)
     Response: {grams_co2_per_kwh: 385}

  6. Calculate carbon emissions:
     carbon_gco2 = energy_kwh × grams_co2_per_kwh

  7. Export metrics to Prometheus:
     greenscale_node_power_consumption_watts{node_id, zone, hvac_zone} = total_power
     greenscale_node_cpu_power_watts{node_id} = cpu_power
     greenscale_node_memory_power_watts{node_id} = memory_power
     greenscale_node_energy_consumption_kwh_total{node_id} += energy_kwh
     greenscale_node_carbon_emissions_gco2_total{node_id, location} += carbon_gco2
     greenscale_cluster_power_total_watts = sum(all nodes)
```

### 4. VM State Synchronization Flow

**Frequency:** Every 30 seconds (configurable: SYNC_INTERVAL_SECONDS)

```
Power Management Service Background Task:
  1. gRPC: vmEngine.ListVms()
     Response: [
       {vm_id: "k3s-agent-1", state: "Running", ipv4: "192.168.64.5"},
       {vm_id: "k3s-agent-2", state: "Stopped", ipv4: ""}
     ]

  2. Query etcd: /greenscale/nodes/*/state
     Expected states from PMS perspective

  3. Compare states:
     FOR each vm:
       etcd_state = etcd.get(f"/greenscale/nodes/{vm_id}/state")

       IF vm.state != etcd_state.power_state:
         # State mismatch detected (manual VM operation)
         Log: "VM {vm_id} state mismatch: etcd={etcd_state}, actual={vm.state}"

         # Update etcd to match reality
         etcd.put(f"/greenscale/nodes/{vm_id}/state", {
           "power_state": vm.state.lower(),  # "running" or "stopped"
           "last_state_change": now(),
           "boot_count": etcd_state.boot_count  # Preserve
         })

         # Emit metric
         pms_state_corrections_total++
```

---

## Service Documentation

### 1. Decision Engine

**Location:** `pkg/decision_engine/`
**Language:** Python 3.11+
**Ports:** gRPC 50051, Metrics 9000

#### Purpose

Makes energy-aware pod placement decisions using a multi-factor cost function that balances resource availability, power consumption, thermal efficiency, and carbon intensity.

#### Key Files

- `server.py` - gRPC server with health checking
- `decision_logic.py` - Cost function implementation
- `node_manager.py` - Data fetching (etcd, K8s API, Prometheus)

#### Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `SUSTAINABILITY_SIGNALS_ADDR` | `sustainability-signals.greenscale.svc.cluster.local:50053` | Sustainability signals gRPC endpoint |
| `DEFAULT_LOCATION` | `local` | Default location for carbon intensity queries |
| `DEFAULT_ZONE` | `z0` | Default HVAC zone |
| `METRICS_PORT` | `9000` | Prometheus metrics port |
| `PROMETHEUS_BASE_URL` | `http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090` | Prometheus URL |
| `ETCD_ENDPOINTS` | `etcd.datastore.svc.cluster.local:2379` | etcd connection string |
| `WEIGHT_ENERGY` | `1.0` | Energy cost weight |
| `WEIGHT_WAKEUP` | `1.0` | Wake-up penalty weight |
| `WEIGHT_THERMAL` | `0.5` | Thermal cost weight |
| `WEIGHT_RENEWABLE` | `0.5` | Carbon/renewable mismatch weight |
| `CPU_POWER_DELTA_WATTS` | `50.0` | Dynamic CPU power per core |
| `MEM_POWER_DELTA_WATTS` | `20.0` | Dynamic memory power per GB |
| `WAKEUP_PENALTY_VALUE` | `1000.0` | Penalty for cold-booting stopped nodes |

#### API Definition

```protobuf
service DecisionEngine {
  rpc GetOptimalNode (PodPlacementRequest) returns (NodePlacementResponse);
}

message PodPlacementRequest {
  string namespace = 1;
  string pod_name = 2;
  map<string, string> labels = 3;
  map<string, string> resource_requests = 4;  // "cpu": "2000m", "memory": "4Gi"
}

message NodePlacementResponse {
  string node_name = 1;  // Selected node ID
  string reason = 2;     // Human-readable placement reason
}
```

#### Cost Function Algorithm

```python
# Per-node cost calculation
energy_cost = idle_power_watts + (cpu_fraction × CPU_POWER_DELTA) + (mem_fraction × MEM_POWER_DELTA)
wakeup_cost = WAKEUP_PENALTY_VALUE if power_state == "stopped" else 0.0
thermal_cost = temperature_c  # Direct value (15-30°C typical)
renewable_cost = carbon_intensity_gco2_kwh / 10.0  # Normalized

total_cost = (WEIGHT_ENERGY × energy_cost) +
             (WEIGHT_WAKEUP × wakeup_cost) +
             (WEIGHT_THERMAL × thermal_cost) +
             (WEIGHT_RENEWABLE × renewable_cost)

# Select node with minimum total_cost
```

#### Data Sources

1. **etcd**: Node metadata (hardware specs, zones, locations)
2. **Kubernetes API**: Node capacity (allocatable resources), pod requests (accurate availability)
3. **Prometheus** (optional): CPU/memory utilization for cost adjustment
4. **Sustainability Signals**: Carbon intensity per location, thermal data per HVAC zone

#### Metrics Exported

- `decision_engine_rpc_requests_total{method}` - Total gRPC requests
- `decision_engine_rpc_errors_total{method}` - gRPC errors
- `decision_engine_rpc_latency_seconds{method}` - Request latency histogram
- `decision_engine_last_carbon_g_per_kwh` - Last carbon intensity value
- `decision_engine_last_zone_temperature_c` - Last thermal temperature
- `decision_engine_cluster_cpu_utilization_ratio` - Cluster-wide CPU utilization
- `decision_engine_cluster_memory_utilization_ratio` - Cluster-wide memory utilization

#### Running Locally

```bash
cd pkg/decision_engine
pip install -r requirements.txt

# Generate gRPC code
python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. decision_engine.proto

# Set environment
export ETCD_ENDPOINTS=localhost:2379
export PROMETHEUS_BASE_URL=http://localhost:9090
export SUSTAINABILITY_SIGNALS_ADDR=localhost:50053

# Run server
python server.py
```

#### Testing

```bash
# Health check
grpcurl -plaintext localhost:50051 grpc.health.v1.Health/Check

# Test placement decision
grpcurl -plaintext -d '{
  "namespace": "default",
  "pod_name": "nginx-test",
  "resource_requests": {"cpu": "500m", "memory": "512Mi"}
}' localhost:50051 decision_engine.DecisionEngine/GetOptimalNode
```

---

### 2. Consolidation Engine

**Location:** `pkg/consolidation_engine/`
**Language:** Python 3.11+
**Ports:** gRPC 50052, Metrics 9000

#### Purpose

Continuously monitors cluster utilization and consolidates workloads onto fewer nodes, then powers down idle nodes to save energy. Integrates with ML predictions to avoid premature consolidation.

#### Key Files

- `server.py` - gRPC server with periodic analysis timer
- `analysis.py` - Consolidation decision logic with ML integration
- `k8s_integration.py` - Pod migration and node cordoning
- `power_integration.py` - Power management service integration
- `multi_zone_thermal.py` - Zone-aware consolidation
- `metrics.py` - 54 Prometheus metrics

#### Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `PORT` | `50052` | gRPC server port |
| `METRICS_PORT` | `9000` | Prometheus metrics port |
| `CONSOLIDATION_INTERVAL_SECONDS` | `300` | Analysis frequency (5 min) |
| `PLACEMENT_COOLDOWN_SECONDS` | `300` | Avoid consolidating recently placed nodes (5 min) |
| `CONSOLIDATION_COOLDOWN_SECONDS` | `600` | Min time between consolidations (10 min) |
| `LOW_UTILIZATION_THRESHOLD` | `0.50` | Nodes below 50% are consolidation candidates |
| `HIGH_UTILIZATION_THRESHOLD` | `0.80` | Nodes above 80% cannot receive workloads |
| `HIGH_CARBON_THRESHOLD` | `200` | gCO₂/kWh threshold for aggressive mode |
| `HIGH_TEMP_THRESHOLD` | `28` | Celsius threshold for aggressive mode |
| `SUSTAINABILITY_SIGNALS_ADDR` | `sustainability-signals.greenscale.svc.cluster.local:50053` | Signals endpoint |
| `PREDICTIVE_ENGINE_ADDR` | `predictive-scaling-engine.greenscale.svc.cluster.local:50054` | ML endpoint |
| `POWER_MANAGEMENT_URL` | `http://power-management-service.greenscale.svc.cluster.local:8000` | PMS REST API |
| `PROMETHEUS_BASE_URL` | `http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090` | Prometheus URL |
| `ENERGY_COST_PER_KWH` | `0.12` | USD per kWh for cost calculation |
| `NODE_POWER_WATTS` | `400` | Default node power consumption |
| `DECISION_ENGINE_INTEGRATION` | `true` | Enable placement notifications |

#### API Definition

```protobuf
service ConsolidationEngine {
  rpc TriggerConsolidation (ConsolidationRequest) returns (ConsolidationStatus);
  rpc NotifyPlacement (PlacementNotification) returns (ConsolidationStatus);
  rpc GetConsolidationStatus (StatusRequest) returns (ConsolidationStatus);
}

message ConsolidationRequest {
  bool dry_run = 1;
}

message PlacementNotification {
  string node_name = 1;
  int64 timestamp_ms = 2;
}

message ConsolidationStatus {
  bool success = 1;
  string message = 2;
  repeated string affected_nodes = 3;
}
```

#### Consolidation Algorithm

```python
# Reserved namespaces (never consolidated)
RESERVED_NAMESPACES = {'kube-system', 'kube-public', 'kube-node-lease',
                       'greenscale', 'monitoring', 'datastore'}

# Mode selection
if carbon_intensity > 200 OR temperature > 28:
    mode = "aggressive"
else:
    mode = "normal"

# Node categorization (by avg of CPU + memory utilization)
low_util < 50%
medium_util 50-80%
high_util > 80%

# ML override check
ml_response = PredictiveScalingEngine.PredictScaling()
if ml_response.action == "scale_up" AND ml_response.confidence > 0.75:
    ABORT consolidation  # Demand is increasing
if ml_response.action == "scale_down" AND ml_response.confidence > 0.80:
    mode = "aggressive"  # Safe to consolidate aggressively

# Select nodes to evacuate
if mode == "aggressive":
    nodes_to_evacuate = ALL low_util customer nodes
else:
    nodes_to_evacuate = [ONE low_util customer node]

# CRITICAL: Capacity feasibility check
total_cpu_needed = sum(pod_cpu_requests on nodes_to_evacuate)
total_mem_needed = sum(pod_mem_requests on nodes_to_evacuate)

for remaining_node in (all_nodes - nodes_to_evacuate):
    available_cpu = remaining_node.allocatable_cpu - current_requests
    available_mem = remaining_node.allocatable_memory - current_requests

    # Apply 10% safety margin
    if (available_cpu * 0.9 > total_cpu_needed AND
        available_mem * 0.9 > total_mem_needed):
        # At least one node can accommodate workload
        PROCEED with consolidation
        break
else:
    ABORT consolidation  # No feasible target node

# Execute migration
for node in nodes_to_evacuate:
    kubectl cordon {node}
    for pod in pods_on_node:
        kubectl delete pod {pod} --grace-period=30

    # Apply cooldown taint (prevents immediate re-scheduling)
    kubectl taint node {node} greenscale.io/consolidation-cooldown=true:NoSchedule

    # Power down
    POST /nodes/{node}/power-off
```

#### Metrics Exported (54 total)

**Key metrics:**
- `consolidation_engine_consolidations_total{status}` - Total consolidation runs
- `consolidation_engine_energy_saved_kwh` - Cumulative energy saved (Counter)
- `consolidation_engine_cost_saved_usd` - Cumulative cost saved (Counter)
- `consolidation_engine_pods_migrated_total` - Total pods migrated
- `consolidation_engine_nodes_powered_down_total` - Total nodes powered down
- `consolidation_engine_mode{mode}` - Current mode (normal/aggressive)
- `consolidation_engine_nodes_available{utilization}` - Node count by utilization category

See `metrics.py` for complete list.

#### Running Locally

```bash
cd pkg/consolidation_engine
pip install -r requirements.txt
python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. *.proto
export KUBECONFIG=../../k3s-kubeconfig.yaml
python server.py
```

#### Testing

```bash
# Trigger manual consolidation
grpcurl -plaintext -d '{"dry_run": false}' \
  localhost:50052 consolidation_engine.ConsolidationEngine/TriggerConsolidation

# Check status
grpcurl -plaintext -d '{}' \
  localhost:50052 consolidation_engine.ConsolidationEngine/GetConsolidationStatus
```

---

### 3. Predictive Scaling Engine

**Location:** `pkg/predictive_scaling_engine/`
**Language:** Python 3.11+
**Ports:** gRPC 50054, Metrics 9004

#### Purpose

Uses hybrid ML model (Random Forest + LSTM) to forecast CPU/memory utilization and provide scale-up/down recommendations with confidence scores.

#### Key Files

- `serve.py` - gRPC inference server
- `models.py` - Hybrid ML model (Random Forest + LSTM)
- `data_collector.py` - Prometheus data collection
- `train.py` - Model training pipeline

#### Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `PROMETHEUS_BASE_URL` | `http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090` | Prometheus URL |
| `GRPC_PORT` | `50054` | gRPC server port |
| `METRICS_PORT` | `9004` | Prometheus metrics port |
| `MODEL_PATH` | `/models/model.pkl` | Trained model location (PVC) |
| `MAX_UTILIZATION` | `0.85` | Threshold for scale-up recommendation |
| `MIN_UTILIZATION` | `0.30` | Threshold for scale-down recommendation |
| `TARGET_UTILIZATION` | `0.575` | Target utilization for maintain action |

#### API Definition

```protobuf
service PredictiveService {
  rpc PredictScaling (PredictionRequest) returns (PredictionResponse);
  rpc GetModelHealth (HealthRequest) returns (HealthResponse);
}

message PredictionRequest {
  int32 lookforward_minutes = 1;  // Currently unused, predictions are fixed horizon
}

message PredictionResponse {
  double predicted_cpu_usage = 1;        // Per-node predicted CPU (0-1)
  double predicted_memory_usage = 2;     // Per-node predicted memory (0-1)
  int32 recommended_nodes = 3;           // Model output (not used in decision)
  string action = 4;                     // "scale_up", "scale_down", "maintain"
  double confidence = 5;                 // 0.0-1.0
}
```

#### Decision Logic

```python
# Threshold-based decision (ignores recommended_nodes)
if predicted_cpu_per_node > MAX_UTILIZATION:  # 0.85
    action = "scale_up"
    confidence = min((predicted_cpu - 0.85) / 0.15, 1.0)

elif predicted_cpu_per_node < MIN_UTILIZATION:  # 0.30
    action = "scale_down"
    confidence = min((0.30 - predicted_cpu) / 0.30, 1.0)

else:
    action = "maintain"
    distance = abs(predicted_cpu - TARGET_UTILIZATION)  # 0.575
    confidence = 1.0 - min(distance / 0.55, 1.0)
```

#### Features Used

```python
# Temporal features
'hour' (0-23), 'day_of_week' (0-6), 'is_weekend' (0/1), 'is_business_hours' (0/1)

# CPU lag features (10-minute historical window)
'cpu_lag_1', 'cpu_lag_2', 'cpu_lag_5', 'cpu_lag_10'  # 1, 2, 5, 10 min ago
'cpu_ma_10', 'cpu_std_10', 'cpu_trend'  # Rolling mean, std, trend

# Memory lag features
'mem_lag_1', 'mem_lag_2', 'mem_lag_5', 'mem_lag_10'
'mem_ma_10', 'mem_std_10', 'mem_trend'

# Environmental features (optional)
'carbon_intensity', 'hvac_temp'
```

#### Model Storage

- PVC mount: `/models/`
- Init container generates initial model if missing (bootstrap)
- Model metadata: `r2_score`, `model_version`

#### Metrics Exported

- `predictive_scaling_rpc_requests_total{method, status}` - Total requests
- `predictive_scaling_rpc_latency_seconds{method}` - Request latency
- `predictive_scaling_model_accuracy` - R² score
- `predictive_scaling_predictions_total` - Total predictions served
- `predictive_scaling_inference_latency_seconds` - Inference time
- `predictive_scaling_predicted_cpu_usage` - Last predicted CPU
- `predictive_scaling_prediction_confidence` - Last confidence score
- `predictive_scaling_service_health` - Health status (healthy/degraded/critical)
- `predictive_scaling_model_loaded` - 1 if model loaded, 0 otherwise

#### Running Locally

```bash
cd pkg/predictive_scaling_engine
pip install -r requirements.txt

# Bootstrap model (if no historical data)
python train_mock.py

# Start server
python serve.py
```

#### Testing

```bash
grpcurl -plaintext -d '{"lookforward_minutes": 15}' \
  localhost:50054 predictive_scaling.PredictiveService/PredictScaling
```

---

### 4. Sustainability Signals Service

**Location:** `pkg/sustainability_signals/`
**Language:** Python 3.11+
**Ports:** gRPC 50053, Metrics 9000

#### Purpose

Aggregates sustainability data from external APIs (WattTime MOER) and internal sources (etcd HVAC zones), providing unified gRPC interface for carbon intensity and thermal data.

#### Key Files

- `server.py` - gRPC server with background energy monitoring
- `carbon_provider.py` - WattTime API client with caching
- `thermal_provider.py` - etcd HVAC zone reader

#### Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `PORT` | `50053` | gRPC server port |
| `METRICS_PORT` | `9000` | Prometheus metrics port |
| `ETCD_ENDPOINTS` | `etcd.datastore.svc.cluster.local:2379` | etcd connection |
| `PROMETHEUS_BASE_URL` | `http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090` | Prometheus URL |
| `ENERGY_UPDATE_INTERVAL` | `30` | Energy aggregation interval (seconds) |
| `WATTTIME_USERNAME` | `""` | WattTime API username |
| `WATTTIME_PASSWORD` | `""` | WattTime API password |
| `CARBON_CACHE_TTL_SECONDS` | `600` | Carbon data cache duration (10 min) |
| `WATTTIME_REGION_CACHE_TTL` | `86400` | Region mapping cache (24 hr) |

#### API Definition

```protobuf
service SustainabilitySignals {
  rpc GetCarbonIntensity (LocationRequest) returns (CarbonIntensityResponse);
  rpc GetThermalData (ZoneRequest) returns (ThermalDataResponse);
}

message LocationRequest {
  string location = 1;  // e.g., "US", "local"
}

message CarbonIntensityResponse {
  double grams_co2_per_kwh = 1;
  string source = 2;  // "WattTime API" or "mock-demo-mode"
}

message ZoneRequest {
  string zone_id = 1;  // e.g., "hvac-zone-1"
}

message ThermalDataResponse {
  double temperature_c = 1;
  double humidity_percent = 2;
  string source = 3;  // "etcd" or "mock-demo-mode"
}
```

#### Data Sources

**Carbon Intensity:**
- Primary: WattTime MOER API (location → region mapping → MOER)
- Cache: 10-minute TTL
- Fallback: Mock values if API unavailable

**Thermal Data:**
- etcd: `/greenscale/hvac_zones/{zone_id}`
- Written by BMS Data Feeder
- Real-time (no cache)

#### Background Thread

Runs every 30s (configurable):
```python
# Aggregates total energy consumption
power_metrics = prometheus.query("greenscale_node_power_consumption_watts")
total_power_kw = sum(power_metrics) / 1000
energy_kwh = (total_power_kw * interval_seconds) / 3600

# Exports metric
greenscale_total_energy_consumption_kwh{cluster="default"} += energy_kwh
```

#### Metrics Exported

- `sustainability_signals_rpc_requests_total{method}` - Total requests
- `sustainability_signals_rpc_latency_seconds{method}` - Latency histogram
- `sustainability_signals_rpc_errors_total{method, error_type}` - Error counter
- `greenscale_carbon_intensity_gco2_kwh{location, provider}` - Current carbon intensity
- `greenscale_total_energy_consumption_kwh{cluster}` - Cumulative energy (Counter)

#### Running Locally

```bash
cd pkg/sustainability_signals
pip install -r requirements.txt
export WATTTIME_USERNAME=your_username
export WATTTIME_PASSWORD=your_password
python server.py
```

#### Testing

```bash
# Test carbon intensity
grpcurl -plaintext -d '{"location": "US"}' \
  localhost:50053 sustainability_signals.SustainabilitySignals/GetCarbonIntensity

# Test thermal data
grpcurl -plaintext -d '{"zone_id": "hvac-zone-1"}' \
  localhost:50053 sustainability_signals.SustainabilitySignals/GetThermalData
```

---

### 5. Power Management Service

**Location:** `pkg/power_management_service/`
**Language:** Python 3.11+
**Ports:** REST 8000, Metrics 9000

#### Purpose

Manages node lifecycle (registration, power on/off) via vmEngine integration, persists state in etcd, and synchronizes VM state automatically.

#### Key Files

- `main.py` - FastAPI application with background sync task
- `services.py` - NodeService with vmEngine gRPC client
- `config.py` - Settings management
- `sync.py` - VM state synchronization logic

#### Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `PORT` | `8000` | REST API port |
| `ETCD_ENDPOINTS` | `etcd.datastore.svc.cluster.local:2379` | etcd connection |
| `VMENGINE_ADDR` | `vmengine.greenscale.svc.cluster.local:5209` | vmEngine gRPC endpoint |
| `SYNC_ENABLED` | `true` | Enable VM state synchronization |
| `SYNC_INTERVAL_SECONDS` | `30` | Sync frequency |
| `SIMULATE_BOOT_TIME` | `30` | Simulated boot time (seconds) |
| `SIMULATE_SHUTDOWN_TIME` | `10` | Simulated shutdown time (seconds) |

#### REST API

```python
POST /nodes/{node_id}/power-on
  - Calls vmEngine.StartVm()
  - Updates etcd state to "running"
  - Increments boot_count
  Returns: PowerActionResponse

POST /nodes/{node_id}/power-off
  - Calls vmEngine.StopVm()
  - Updates etcd state to "stopped"
  Returns: PowerActionResponse

GET /nodes/{node_id}
  Returns: NodeInfo (metadata + state)

GET /nodes
  Returns: List[NodeInfo]

POST /nodes
  Body: NodeRegistration
  - Registers new node in etcd
  Returns: NodeInfo

DELETE /nodes/{node_id}
  - Deletes node from etcd

GET /health
  Returns: HealthResponse

GET /metrics
  Returns: Prometheus metrics
```

#### etcd Data Structure

**Node Metadata:** `/greenscale/nodes/{node_id}/metadata`
```json
{
  "node_id": "k3s-agent1",
  "multipass_vm_name": "k3s-agent1",
  "ipmi_address": "192.168.64.5",
  "zone": "z0",
  "location": "US",
  "hvac_zone": "hvac-zone-1",
  "hardware": {
    "cpu_cores": 2,
    "memory_gb": 4,
    "power_draw_idle_watts": 100,
    "power_draw_max_watts": 200,
    "boot_time_seconds": 30
  }
}
```

**Node State:** `/greenscale/nodes/{node_id}/state`
```json
{
  "power_state": "running",
  "last_state_change": "2025-11-18T10:30:00Z",
  "boot_count": 5
}
```

#### VM State Synchronization

Background task runs every 30s:
```python
1. vmEngine.ListVms() → actual VM states
2. etcd.get(/greenscale/nodes/*/state) → expected states
3. Compare: IF actual != expected:
     Log mismatch
     etcd.put(state = actual)  # Correct to reality
     pms_state_corrections_total++
```

#### Metrics Exported

- `pms_actions_total{action, status}` - Power actions counter
- `pms_state_corrections_total` - VM state sync corrections

#### Running Locally

```bash
cd pkg/power_management_service
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```

#### Testing

```bash
# Register node
curl -X POST http://localhost:8000/nodes \
  -H "Content-Type: application/json" \
  -d '{
    "node_id": "test-node",
    "multipass_vm_name": "test-vm",
    "zone": "z0",
    "location": "US",
    "hvac_zone": "hvac-zone-1",
    "hardware": {
      "cpu_cores": 2,
      "memory_gb": 4,
      "power_draw_idle_watts": 100,
      "power_draw_max_watts": 200
    }
  }'

# Power off
curl -X POST http://localhost:8000/nodes/test-node/power-off

# Power on
curl -X POST http://localhost:8000/nodes/test-node/power-on
```

---

### 6. Power Monitor

**Location:** `pkg/power_monitor/`
**Language:** Python 3.11+
**Ports:** Metrics 9003

#### Purpose

Calculates real-time power consumption using linear model based on CPU/memory utilization, queries carbon intensity, and exports comprehensive power/energy/carbon metrics.

#### Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `PROMETHEUS_BASE_URL` | `http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090` | Prometheus URL |
| `ETCD_ENDPOINTS` | `etcd.datastore.svc.cluster.local:2379` | etcd connection |
| `SUSTAINABILITY_SIGNALS_ADDR` | `sustainability-signals.greenscale.svc.cluster.local:50053` | Signals endpoint |
| `METRICS_PORT` | `9003` | Prometheus exporter port |
| `UPDATE_INTERVAL_SECONDS` | `30` | Calculation frequency |
| `DEFAULT_CARBON_INTENSITY` | `300.0` | Fallback gCO₂/kWh if Signals unavailable |

#### Power Calculation Algorithm

```python
# Linear power model (from power_calculator.py)
def calculate_power(cpu_utilization, memory_utilization,
                    power_idle_watts, power_max_watts, memory_gb):
    # CPU dynamic power (proportional to utilization)
    cpu_power_watts = (power_max_watts - power_idle_watts) × cpu_utilization

    # Memory static power (2W per GB)
    memory_power_watts = memory_gb × 2.0

    # Total power
    total_power_watts = power_idle_watts + cpu_power + memory_power

    return {
        'power_total_watts': total_power,
        'power_cpu_watts': cpu_power,
        'power_memory_watts': memory_power
    }

# Energy calculation
interval_seconds = 30
energy_kwh = (power_watts × interval_seconds) / 3600000

# Carbon calculation
carbon_gco2 = energy_kwh × carbon_intensity_gco2_kwh
```

#### Data Sources

1. **Prometheus:**
   ```promql
   # CPU utilization
   rate(node_cpu_seconds_total{mode!="idle", instance=~".*{node_id}.*"}[2m])

   # Memory utilization
   1 - (node_memory_MemAvailable_bytes{instance=~".*{node_id}.*"} /
        node_memory_MemTotal_bytes{instance=~".*{node_id}.*"})
   ```

2. **etcd:** `/greenscale/nodes/{node_id}/metadata` (hardware specs)

3. **Sustainability Signals:** gRPC GetCarbonIntensity(location)

#### Metrics Exported

```python
# Power metrics
greenscale_node_power_consumption_watts{node_id, zone, hvac_zone}  # Gauge
greenscale_node_cpu_power_watts{node_id}  # Gauge
greenscale_node_memory_power_watts{node_id}  # Gauge

# Utilization metrics
greenscale_node_cpu_utilization_ratio{node_id}  # Gauge (0-1)
greenscale_node_memory_utilization_ratio{node_id}  # Gauge (0-1)

# Energy metrics (cumulative)
greenscale_node_energy_consumption_kwh_total{node_id}  # Counter
greenscale_cluster_energy_consumption_kwh_total{cluster}  # Counter

# Carbon metrics (cumulative)
greenscale_node_carbon_emissions_gco2_total{node_id, location}  # Counter

# Cluster aggregates
greenscale_cluster_power_total_watts{cluster}  # Gauge
```

#### Running Locally

```bash
cd pkg/power_monitor
pip install -r requirements.txt
python server.py

# View metrics
curl http://localhost:9003/metrics
```

---

### 7. BMS Data Feeder

**Location:** `pkg/bms_data_feeder/`
**Language:** Python 3.11+
**Ports:** Metrics 9002

#### Purpose

Simulates Building Management System by generating realistic HVAC zone data (temperature, humidity, energy consumption) and writing to etcd for Sustainability Signals consumption.

#### Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `ETCD_ENDPOINTS` | `localhost:2379` | etcd connection |
| `UPDATE_INTERVAL_SECONDS` | `30` | Simulation update frequency |
| `METRICS_PORT` | `9002` | Prometheus exporter port |

#### HVAC Zones Simulated

```python
# Zone 1: Cool (optimal for consolidation)
base_temp: 20.0°C, humidity: 45%, energy: 3.5 kWh

# Zone 2: Medium (normal)
base_temp: 22.0°C, humidity: 47%, energy: 4.2 kWh

# Zone 3: Hot (should evacuate)
base_temp: 26.0°C, humidity: 52%, energy: 6.8 kWh

# Default: Fallback zone
base_temp: 22.0°C, humidity: 45%, energy: 5.0 kWh
```

#### Simulation Features

- **Time-of-day variations:** Warmer 9am-6pm, cooler at night (±2°C)
- **Gradual drift:** Slow temperature/humidity changes
- **Random fluctuations:** Small random noise
- **Cooling load:** Energy consumption based on temperature delta

#### etcd Data Structure

Key: `/greenscale/hvac_zones/{zone_id}`

```json
{
  "zone_id": "hvac-zone-1",
  "base_temperature_c": 20.0,
  "base_humidity_percent": 45.0,
  "energy_consumption_kwh": 3.5,
  "temperature_variance": 2.0,
  "humidity_variance": 5.0,
  "current_temperature_c": 20.8,
  "current_humidity_percent": 46.2,
  "last_updated": "2025-11-18T10:30:00"
}
```

#### Metrics Exported

- `bms_feeder_updates_total{zone}` - Update counter
- `bms_feeder_update_errors_total{zone}` - Error counter
- `bms_feeder_zone_temperature_celsius{zone}` - Current temperature
- `bms_feeder_zone_humidity_percent{zone}` - Current humidity
- `bms_feeder_zone_energy_kwh{zone}` - Current energy consumption

#### Running Locally

```bash
cd pkg/bms_data_feeder
pip install -r requirements.txt
python bms_data.py
```

---

### 8. Workload Simulator

**Location:** `pkg/workload_simulator/`
**Language:** Python 3.11+
**Ports:** REST 8100, Metrics 9000

#### Purpose

Generates CPU/memory stress workloads via Kubernetes Jobs for testing consolidation and scaling behavior.

#### Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `PORT` | `8100` | REST API port |

#### REST API

```python
POST /stress/start
  Body: {
    "intensity": "medium",  # "low", "medium", "high"
    "duration_seconds": 300,
    "target_node": "k3s-agent1"  # Optional
  }
  Returns: {
    "job_id": "stress-abc123",
    "status": "running",
    "intensity": "medium",
    "target_node": "k3s-agent1",
    "duration_seconds": 300
  }

POST /stress/stop/{job_id}
  - Deletes Kubernetes Job
  Returns: {"status": "stopped"}

GET /stress/status/{job_id}
  Returns: Job status

GET /stress/list
  Returns: List of active stress jobs

GET /health
GET /metrics
```

#### Intensity Levels

```python
low:    cpu=100m,  memory=256Mi
medium: cpu=500m,  memory=512Mi
high:   cpu=1000m, memory=1Gi
```

#### Implementation

Creates Kubernetes Jobs in `customer` namespace:
```yaml
apiVersion: batch/v1
kind: Job
metadata:
  name: stress-{random_id}
  namespace: customer
spec:
  template:
    spec:
      schedulerName: greenscale-scheduler  # Uses GreenScale
      nodeSelector:
        kubernetes.io/hostname: {target_node}  # If specified
      containers:
      - name: stress
        image: polinux/stress
        resources:
          requests:
            cpu: {cpu_request}
            memory: {mem_request}
        command:
        - stress
        - --cpu {threads}
        - --timeout {duration}
```

#### Metrics Exported

- `workload_simulator_jobs_total{intensity, status}` - Job counter
- `workload_simulator_active_jobs` - Currently running jobs

#### Running Locally

```bash
cd pkg/workload_simulator
pip install -r requirements.txt
uvicorn main:app --port 8100
```

#### Testing

```bash
curl -X POST http://localhost:8100/stress/start \
  -H "Content-Type: application/json" \
  -d '{"intensity": "medium", "duration_seconds": 300}'
```

---

### 9. Control Panel

**Location:** `pkg/control_panel/`
**Language:** Python 3.11+
**Ports:** REST+Web 8200

#### Purpose

Web-based dashboard for cluster introspection, log visualization, and cluster management (power-off, untaint, stress testing).

#### Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `PORT` | `8200` | HTTP server port |
| `KUBECONFIG` | `None` | Path to kubeconfig (defaults to ~/.kube/config) |
| `CONSOLIDATION_ENGINE_ADDR` | `localhost:50052` | Consolidation gRPC endpoint |
| `WORKLOAD_SIMULATOR_URL` | `http://localhost:8100` | Simulator REST API |
| `POWER_MANAGEMENT_SERVICE_URL` | `http://localhost:8080` | PMS REST API |

#### REST API

```python
GET /
  - Dashboard HTML

GET /health

GET /api/nodes
  - Node status with CPU/memory/pod counts

GET /api/decisions?limit=20
  - Parsed decision engine logs

GET /api/consolidations?limit=10
  - Parsed consolidation logs

POST /api/consolidation/trigger
  - Manually trigger consolidation

POST /api/stress/start
  Body: {intensity, duration_seconds, target_node}

POST /api/stress/stop/{job_id}

GET /api/stress/list

GET /api/pods
  - All pods with node mappings

GET /api/customer/workloads
  - Customer namespace workloads

POST /api/customer/deploy
  Body: {image, replicas, cpu, memory}

DELETE /api/customer/{pod_name}

POST /api/nodes/{node_name}/untaint
  - Removes greenscale.io/consolidation-cooldown taint

POST /api/nodes/{node_name}/power-off
  - Force power-off via PMS
```

#### Deployment

- Runs on HOST machine (not in cluster)
- Requires port-forwards for in-cluster services:
  ```bash
  kubectl -n greenscale port-forward svc/consolidation-engine 50052:50052
  kubectl -n greenscale port-forward svc/workload-simulator 8100:8100
  kubectl -n greenscale port-forward svc/power-management-service 8080:8000
  ```

#### Log Parsing

Parses logs from Kubernetes pods:
```python
# Decision engine logs
namespace: greenscale
pod_selector: app=decision-engine

# Consolidation engine logs
namespace: greenscale
pod_selector: app=consolidation-engine
```

#### Running Locally

```bash
cd pkg/control_panel
pip install -r requirements.txt
export KUBECONFIG=../../k3s-kubeconfig.yaml
python main.py
# Open http://localhost:8200
```

---

### 10. vmEngine

**Location:** `pkg/vmengine/`
**Language:** C# .NET 9.0
**Ports:** gRPC 5209

#### Purpose

Manages Multipass VM lifecycle (provision, start, stop, delete) via gRPC API. Wraps Multipass CLI commands with async operations.

#### Key Files

- `Program.cs` - ASP.NET Core gRPC server
- `Services/VmManagerService.cs` - gRPC service implementation
- `Providers/CliMultipassProvider.cs` - Multipass CLI wrapper

#### API Definition

```protobuf
service VmManager {
  rpc ProvisionVm (ProvisionVmRequest) returns (ProvisionVmResponse);
  rpc DeleteVm (DeleteVmRequest) returns (DeleteVmResponse);
  rpc StartVm (StartVmRequest) returns (StartVmResponse);
  rpc StopVm (StopVmRequest) returns (StopVmResponse);
  rpc ListVms (ListVmsRequest) returns (ListVmsResponse);
  rpc GetVmInfo (GetVmInfoRequest) returns (GetVmInfoResponse);
}

message ProvisionVmRequest {
  string name = 1;
  int32 cpus = 2;
  string memory = 3;  // e.g., "4G"
  string disk = 4;    // e.g., "20G"
  string image = 5;   // e.g., "22.04"
}
```

#### Implementation

Wraps Multipass CLI:
```csharp
// ProvisionVm
multipass launch --name {name} --cpus {cpus} --memory {memory} --disk {disk} {image}

// StartVm
multipass start {vm_id}

// StopVm
multipass stop {vm_id}

// DeleteVm
multipass delete {vm_id} [--purge]

// ListVms
multipass list --format json

// GetVmInfo
multipass info {vm_id} --format json
```

#### Deployment

- Runs on HOST machine (not in cluster)
- Exposed via headless Service + manual Endpoints:

```yaml
apiVersion: v1
kind: Service
metadata:
  name: vmengine
  namespace: greenscale
spec:
  clusterIP: None
  ports:
  - port: 5209
---
apiVersion: v1
kind: Endpoints
metadata:
  name: vmengine
  namespace: greenscale
subsets:
- addresses:
  - ip: 192.0.2.1  # Replaced by deploy script with actual host IP
  ports:
  - port: 5209
```

#### Running Locally

```bash
cd pkg/vmengine
dotnet restore
dotnet run
```

#### Testing

```bash
grpcurl -plaintext -d '{
  "name": "test-vm",
  "cpus": 2,
  "memory": "2G",
  "disk": "20G",
  "image": "22.04"
}' localhost:5209 vmmanager.VmManager/ProvisionVm
```

---

### 11. GreenScale Controller

**Location:** `cmd/greenscale-controller/`
**Language:** Python 3.11+
**Framework:** Kopf (Kubernetes Operator)
**Ports:** Metrics 9000

#### Purpose

Kubernetes operator that watches Pod creation events and schedules pods to optimal nodes by calling Decision Engine, handling node power-on if needed.

#### Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `DECISION_ENGINE_ADDR` | `decision-engine.greenscale.svc.cluster.local:50051` | Decision gRPC endpoint |
| `CONSOLIDATION_ENGINE_ADDR` | `consolidation-engine.greenscale.svc.cluster.local:50052` | Consolidation gRPC endpoint |
| `POWER_MANAGEMENT_URL` | `http://power-management-service.greenscale.svc.cluster.local:8000` | PMS REST API |
| `CONSOLIDATION_INTEGRATION_ENABLED` | `false` | Enable placement notifications to Consolidation Engine |
| `METRICS_PORT` | `9000` | Prometheus metrics port |

#### Pod Scheduling Logic

```python
SKIP_NAMESPACES = {
    'kube-system', 'kube-public', 'kube-node-lease',
    'greenscale', 'monitoring', 'datastore'
}

@kopf.on.create('', 'v1', 'pods')
def pod_created(spec, name, namespace, ...):
    # Filters
    if spec.get('schedulerName') != 'greenscale-scheduler':
        return  # Skip (not our responsibility)

    if spec.get('nodeName'):
        return  # Already scheduled

    if namespace in SKIP_NAMESPACES:
        return  # System namespace

    if spec.get('nodeSelector') or spec.get('affinity'):
        return  # Has constraints (let default scheduler handle)

    # Get optimal node
    response = DecisionEngine.GetOptimalNode(PodPlacementRequest{
        namespace: namespace,
        pod_name: name,
        labels: spec.metadata.labels,
        resource_requests: spec.containers[0].resources.requests
    })

    node_name = response.node_name

    # Check node power state
    node_info = GET /nodes/{node_name}  # PMS REST API

    if node_info.power_state == "stopped":
        # Power on and wait
        POST /nodes/{node_name}/power-on

        # Poll for Ready status (timeout: 90s)
        for attempt in range(18):  # 18 × 5s = 90s
            node = k8s_api.read_node(node_name)
            for condition in node.status.conditions:
                if condition.type == "Ready" and condition.status == "True":
                    break  # Node is ready
            time.sleep(5)
        else:
            raise TimeoutError(f"Node {node_name} not ready after 90s")

    # Bind pod to node
    k8s_api.create_namespaced_binding(
        namespace=namespace,
        body=V1Binding(
            metadata=V1ObjectMeta(name=name),
            target=V1ObjectReference(
                kind="Node",
                api_version="v1",
                name=node_name
            )
        )
    )

    # (Optional) Notify consolidation engine
    if CONSOLIDATION_INTEGRATION_ENABLED:
        ConsolidationEngine.NotifyPlacement(PlacementNotification{
            node_name: node_name,
            timestamp_ms: now_ms()
        })
```

#### Metrics Exported

- `controller_consolidation_notifications_total{status}` - Placement notifications
- `controller_consolidation_integration_health` - Integration health status

#### Running Locally

```bash
cd cmd/greenscale-controller
pip install -r requirements.txt
export KUBECONFIG=../../k3s-kubeconfig.yaml
kopf run controller.py --verbose
```

---

## Configuration Reference

### Decision Engine Complete Variables

```bash
SUSTAINABILITY_SIGNALS_ADDR="sustainability-signals.greenscale.svc.cluster.local:50053"
DEFAULT_LOCATION="local"
DEFAULT_ZONE="z0"
METRICS_PORT="9000"
PROMETHEUS_BASE_URL="http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090"
ETCD_ENDPOINTS="etcd.datastore.svc.cluster.local:2379"

# Cost function weights
WEIGHT_ENERGY="1.0"
WEIGHT_WAKEUP="1.0"
WEIGHT_THERMAL="0.5"
WEIGHT_RENEWABLE="0.5"

# Power model parameters
CPU_POWER_DELTA_WATTS="50.0"
MEM_POWER_DELTA_WATTS="20.0"
WAKEUP_PENALTY_VALUE="1000.0"
```

### Consolidation Engine Complete Variables

```bash
PORT="50052"
METRICS_PORT="9000"
CONSOLIDATION_INTERVAL_SECONDS="300"
PLACEMENT_COOLDOWN_SECONDS="300"
CONSOLIDATION_COOLDOWN_SECONDS="600"

# Thresholds
LOW_UTILIZATION_THRESHOLD="0.50"
HIGH_UTILIZATION_THRESHOLD="0.80"
HIGH_CARBON_THRESHOLD="200"
HIGH_TEMP_THRESHOLD="28"

# Service endpoints
SUSTAINABILITY_SIGNALS_ADDR="sustainability-signals.greenscale.svc.cluster.local:50053"
PREDICTIVE_ENGINE_ADDR="predictive-scaling-engine.greenscale.svc.cluster.local:50054"
POWER_MANAGEMENT_URL="http://power-management-service.greenscale.svc.cluster.local:8000"
PROMETHEUS_BASE_URL="http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090"

# Business logic
DEFAULT_LOCATION="local"
DEFAULT_ZONE="z0"
ZONE_MAPPING='{"z0": "us-west", "z1": "us-east", "z2": "eu-central"}'
ZONE_TEMP_THRESHOLDS='{"z0": 28, "z1": 30, "z2": 26}'
ENERGY_COST_PER_KWH="0.12"
CARBON_CREDIT_PER_TON="50"
NODE_POWER_WATTS="400"
HISTORY_RETENTION_DAYS="30"
DECISION_ENGINE_INTEGRATION="true"
```

### Tuning Scenarios

#### Maximum Energy Savings
```bash
LOW_UTILIZATION_THRESHOLD="0.60"  # More aggressive
CONSOLIDATION_INTERVAL_SECONDS="180"  # More frequent
WEIGHT_ENERGY="3.0"  # Prioritize energy in placement
```

#### Maximum Carbon Reduction
```bash
WEIGHT_RENEWABLE="2.0"  # Prioritize carbon in placement
HIGH_CARBON_THRESHOLD="150"  # More aggressive mode trigger
```

#### Performance First
```bash
LOW_UTILIZATION_THRESHOLD="0.30"  # Very conservative consolidation
CONSOLIDATION_INTERVAL_SECONDS="600"  # Less frequent
WEIGHT_ENERGY="0.5"  # Deprioritize energy
```

---

## Data Schema

### etcd Key Structure

```
/greenscale/
├── nodes/
│   ├── {node_id}/
│   │   ├── metadata
│   │   └── state
│
└── hvac_zones/
    ├── hvac-zone-1
    ├── hvac-zone-2
    ├── hvac-zone-3
    └── hvac-zone-4
```

### Complete Schemas

**Node Metadata Example:**
```json
{
  "node_id": "k3s-agent1",
  "multipass_vm_name": "k3s-agent1",
  "ipmi_address": "192.168.64.5",
  "zone": "z0",
  "location": "US",
  "hvac_zone": "hvac-zone-2",
  "hardware": {
    "cpu_cores": 4,
    "memory_gb": 8,
    "power_draw_idle_watts": 100,
    "power_draw_max_watts": 500,
    "boot_time_seconds": 30
  }
}
```

**Node State Example:**
```json
{
  "power_state": "running",
  "last_state_change": "2025-11-18T10:30:00Z",
  "boot_count": 12
}
```

**HVAC Zone Example:**
```json
{
  "zone_id": "hvac-zone-1",
  "base_temperature_c": 20.0,
  "base_humidity_percent": 45.0,
  "energy_consumption_kwh": 3.5,
  "temperature_variance": 2.0,
  "humidity_variance": 5.0,
  "current_temperature_c": 20.8,
  "current_humidity_percent": 46.2,
  "last_updated": "2025-11-18T10:30:15Z"
}
```

---

## Deployment Guide

### Production Deployment

#### High Availability Configuration

```yaml
# Stateless services - can scale horizontally
apiVersion: apps/v1
kind: Deployment
metadata:
  name: decision-engine
spec:
  replicas: 3  # Load-balanced gRPC
  # ...

# Stateful services - single replica only
apiVersion: apps/v1
kind: Deployment
metadata:
  name: consolidation-engine
spec:
  replicas: 1  # Needs leader election for >1
```

#### Resource Limits

```yaml
resources:
  requests:
    cpu: 100m
    memory: 128Mi
  limits:
    cpu: 500m
    memory: 512Mi
```

#### Monitoring Alerts

```yaml
apiVersion: monitoring.coreos.com/v1
kind: PrometheusRule
metadata:
  name: greenscale-alerts
spec:
  groups:
  - name: greenscale-critical
    rules:
    - alert: DecisionEngineDown
      expr: up{job="decision-engine"} == 0
      for: 2m
      labels:
        severity: critical
      annotations:
        summary: "Decision Engine is down"

    - alert: HighDecisionLatency
      expr: greenscale_decision_duration_seconds{quantile="0.99"} > 2
      for: 5m
      labels:
        severity: warning
      annotations:
        summary: "Decision Engine latency above 2s"

    - alert: ConsolidationFailing
      expr: rate(consolidation_engine_consolidations_total{status="failure"}[10m]) > 0.5
      for: 10m
      labels:
        severity: warning
```

---

## Testing

### Integration Testing

```bash
# 1. Deploy cluster
./setup/deploy-all.sh --customer-vms 2

# 2. Verify all services
kubectl -n greenscale get pods

# 3. Create workload
kubectl create deployment test --image=nginx --replicas=5 \
  --overrides='{"spec":{"template":{"spec":{"schedulerName":"greenscale-scheduler"}}}}'

# 4. Verify placement
kubectl get pods -o wide

# 5. Scale down to trigger consolidation
kubectl scale deployment test --replicas=1

# 6. Monitor consolidation
kubectl -n greenscale logs -f deployment/consolidation-engine

# 7. Verify node powered down
multipass list

# 8. Check metrics
curl http://localhost:9003/metrics | grep greenscale_energy_saved_kwh
```

### Load Testing

```bash
# Stress test with simulator
curl -X POST http://localhost:8100/stress/start \
  -H "Content-Type: application/json" \
  -d '{"intensity": "high", "duration_seconds": 600, "replicas": 10}'

# Monitor cluster
watch kubectl top nodes
```

---

## Troubleshooting

### Pods Stuck in Pending

```bash
# Check controller
kubectl -n greenscale logs deployment/greenscale-controller

# Check decision engine
kubectl -n greenscale logs deployment/decision-engine

# Verify nodes registered
kubectl -n datastore exec etcd-0 -- etcdctl get /greenscale/nodes/ --prefix
```

### No Consolidation Happening

```bash
# Check utilization
kubectl -n greenscale logs deployment/consolidation-engine | grep utilization

# Check ML prediction
kubectl -n greenscale logs deployment/predictive-scaling-engine

# Check thresholds
kubectl -n greenscale get configmap consolidation-engine-config -o yaml
```

### Power Monitoring Shows Zero

```bash
# Check metadata in etcd
kubectl -n datastore exec etcd-0 -- etcdctl get /greenscale/nodes/k3s-master/metadata

# Check Prometheus scraping
kubectl -n monitoring port-forward svc/monitoring-kube-prometheus-prometheus 9090:9090
# Visit http://localhost:9090/targets

# Query node_exporter
curl 'http://localhost:9090/api/v1/query?query=node_cpu_seconds_total'
```

### vmEngine Connection Failed

```bash
# Check vmEngine running
ps aux | grep vmEngine
netstat -an | grep 5209

# Check Endpoints
kubectl -n greenscale get endpoints vmengine

# Test connectivity
grpcurl -plaintext <host-ip>:5209 list
```

---

**End of Technical Documentation**

For general overview and quick start, see [new_readme.md](new_readme.md).
