# GreenScale Prometheus Metrics Reference

This document provides a comprehensive reference for all Prometheus metrics exposed by GreenScale services and useful PromQL queries for Grafana dashboards.

## Table of Contents

- [Overview](#overview)
- [Service-Specific Metrics](#service-specific-metrics)
  - [Decision Engine](#decision-engine)
  - [Consolidation Engine](#consolidation-engine)
  - [Sustainability Signals](#sustainability-signals)
  - [Power Management Service](#power-management-service)
  - [GreenScale Exporter](#greenscale-exporter)
- [Standard Metrics](#standard-metrics)
- [Infrastructure Metrics](#infrastructure-metrics)
- [PromQL Query Library](#promql-query-library)
- [Dashboard Recommendations](#dashboard-recommendations)
- [Metrics Quick Reference](#metrics-quick-reference)

---

## Overview

GreenScale services expose Prometheus metrics for observability and monitoring. The metrics architecture includes:

- **Custom Application Metrics**: Business logic and operational metrics specific to each service
- **Standard Python Metrics**: Process and runtime metrics from `prometheus_client`
- **Infrastructure Metrics**: Node and Kubernetes metrics from `kube-prometheus-stack`

### Metrics Endpoints

| Service | Port | Metrics Path | Namespace |
|---------|------|--------------|-----------|
| Decision Engine | 9000 | `/metrics` | `greenscale` |
| Consolidation Engine | 9000 | `/metrics` | `greenscale` |
| Sustainability Signals | 9001 | `/metrics` | `greenscale` |
| Power Management Service | 8000 | `/metrics` | `greenscale` |
| GreenScale Exporter | 9100 | `/metrics` | N/A (standalone) |

### ServiceMonitor Configuration

All GreenScale services are scraped by Prometheus every 30 seconds via ServiceMonitors defined in `deploy/monitoring/servicemonitors.yaml`.

---

## Service-Specific Metrics

### Decision Engine

**Service:** `decision-engine` (gRPC port 50051, metrics port 9000)
**Source:** `pkg/decision_engine/server.py`

The Decision Engine makes synchronous pod placement decisions based on sustainability signals and cluster metrics.

#### RPC Performance Metrics

| Metric Name | Type | Labels | Description |
|-------------|------|--------|-------------|
| `decision_engine_rpc_requests_total` | Counter | `method` | Total number of RPC requests received |
| `decision_engine_rpc_errors_total` | Counter | `method` | Total number of RPC errors |
| `decision_engine_rpc_latency_seconds` | Histogram | `method` | RPC request latency distribution |

**Example Queries:**
```promql
# Request rate
rate(decision_engine_rpc_requests_total[5m])

# Error rate percentage
sum(rate(decision_engine_rpc_errors_total[5m])) /
sum(rate(decision_engine_rpc_requests_total[5m])) * 100

# P95 latency
histogram_quantile(0.95, rate(decision_engine_rpc_latency_seconds_bucket[5m]))

# P99 latency
histogram_quantile(0.99, rate(decision_engine_rpc_latency_seconds_bucket[5m]))
```

#### Sustainability Signal Metrics

| Metric Name | Type | Labels | Description |
|-------------|------|--------|-------------|
| `decision_engine_last_carbon_g_per_kwh` | Gauge | None | Last observed carbon intensity (gCO2/kWh) |
| `decision_engine_last_zone_temperature_c` | Gauge | None | Last observed zone temperature (°C) |

**Example Queries:**
```promql
# Current carbon intensity
decision_engine_last_carbon_g_per_kwh

# Temperature trend
decision_engine_last_zone_temperature_c
```

#### Cluster Resource Metrics

| Metric Name | Type | Labels | Description |
|-------------|------|--------|-------------|
| `decision_engine_cluster_cpu_utilization_ratio` | Gauge | None | Cluster-wide CPU utilization (0-1) |
| `decision_engine_cluster_memory_utilization_ratio` | Gauge | None | Cluster-wide memory utilization (0-1) |

**Example Queries:**
```promql
# CPU utilization percentage
decision_engine_cluster_cpu_utilization_ratio * 100

# Memory utilization percentage
decision_engine_cluster_memory_utilization_ratio * 100

# Resource utilization trend
avg_over_time(decision_engine_cluster_cpu_utilization_ratio[1h]) * 100
```

#### Consolidation Integration Metrics

| Metric Name | Type | Labels | Description |
|-------------|------|--------|-------------|
| `decision_engine_consolidation_notifications_total` | Counter | `status` | Placement notifications sent to consolidation engine |
| `decision_engine_consolidation_integration_health` | Gauge | None | Health of consolidation engine integration (1=healthy, 0=unhealthy) |

**Example Queries:**
```promql
# Notification rate
rate(decision_engine_consolidation_notifications_total[5m])

# Notification success rate
sum(rate(decision_engine_consolidation_notifications_total{status="success"}[5m])) /
sum(rate(decision_engine_consolidation_notifications_total[5m])) * 100

# Integration health
decision_engine_consolidation_integration_health
```

---

### Consolidation Engine

**Service:** `consolidation-engine` (gRPC port 50052, metrics port 9000)
**Source:** `pkg/consolidation_engine/server.py`

The Consolidation Engine performs asynchronous workload consolidation and VM migrations to optimize energy usage.

#### RPC Performance Metrics

| Metric Name | Type | Labels | Description |
|-------------|------|--------|-------------|
| `consolidation_engine_rpc_requests_total` | Counter | `method`, `status` | Total RPC requests by method and status |
| `consolidation_engine_rpc_errors_total` | Counter | `method`, `error_type` | RPC errors by type |
| `consolidation_engine_rpc_latency_seconds` | Histogram | `method` | RPC latency distribution |

**Methods:** `TriggerConsolidation`, `NotifyPlacement`, `GetConsolidationStatus`

**Example Queries:**
```promql
# Request rate by method
sum by (method) (rate(consolidation_engine_rpc_requests_total[5m]))

# Error rate by type
sum by (error_type) (rate(consolidation_engine_rpc_errors_total[5m]))

# P95 latency by method
histogram_quantile(0.95,
  sum by (le, method) (rate(consolidation_engine_rpc_latency_seconds_bucket[5m]))
)
```

#### Sustainability Signal Metrics

| Metric Name | Type | Labels | Description |
|-------------|------|--------|-------------|
| `consolidation_engine_last_carbon_g_per_kwh` | Gauge | None | Last observed carbon intensity |
| `consolidation_engine_last_zone_temperature_c` | Gauge | None | Last observed zone temperature |

**Example Queries:**
```promql
# Carbon intensity comparison
consolidation_engine_last_carbon_g_per_kwh

# Temperature delta between engines
abs(decision_engine_last_zone_temperature_c -
    consolidation_engine_last_zone_temperature_c)
```

#### Cluster Resource Metrics

| Metric Name | Type | Labels | Description |
|-------------|------|--------|-------------|
| `consolidation_engine_cluster_cpu_utilization_ratio` | Gauge | None | Cluster CPU utilization (0-1) |
| `consolidation_engine_cluster_memory_utilization_ratio` | Gauge | None | Cluster memory utilization (0-1) |

**Example Queries:**
```promql
# CPU utilization percentage
consolidation_engine_cluster_cpu_utilization_ratio * 100

# Memory pressure indicator (>80%)
consolidation_engine_cluster_memory_utilization_ratio > 0.8
```

#### Consolidation Operations Metrics

| Metric Name | Type | Labels | Description |
|-------------|------|--------|-------------|
| `consolidation_engine_consolidations_total` | Counter | `status` | Total consolidation operations executed |
| `consolidation_engine_consolidations_failed_total` | Counter | `reason` | Failed consolidations by reason |

**Example Queries:**
```promql
# Consolidations per hour
increase(consolidation_engine_consolidations_total[1h])

# Success rate
sum(rate(consolidation_engine_consolidations_total{status="success"}[5m])) /
sum(rate(consolidation_engine_consolidations_total[5m])) * 100

# Failure breakdown
sum by (reason) (rate(consolidation_engine_consolidations_failed_total[5m]))
```

#### Energy Savings Metrics

| Metric Name | Type | Labels | Description |
|-------------|------|--------|-------------|
| `consolidation_engine_energy_saved_kwh` | Counter | None | Cumulative energy saved (kWh) |
| `consolidation_engine_cost_saved_usd` | Counter | None | Cumulative cost saved (USD) |

**Example Queries:**
```promql
# Energy saved per hour
rate(consolidation_engine_energy_saved_kwh[1h])

# Daily energy savings
increase(consolidation_engine_energy_saved_kwh[24h])

# Cost savings rate
rate(consolidation_engine_cost_saved_usd[1h])

# Total savings to date
consolidation_engine_cost_saved_usd
```

#### Integration Health Metrics

| Metric Name | Type | Labels | Description |
|-------------|------|--------|-------------|
| `consolidation_engine_integration_health` | Gauge | `service` | Health of external integrations (1=healthy, 0=unhealthy) |
| `consolidation_engine_prometheus_query_failures_total` | Counter | None | Failed Prometheus queries |

**Services:** `prometheus`, `signals`

**Example Queries:**
```promql
# Integration health matrix
consolidation_engine_integration_health

# Prometheus query failure rate
rate(consolidation_engine_prometheus_query_failures_total[5m])

# Any unhealthy integrations
count(consolidation_engine_integration_health == 0) > 0
```

#### Decision Engine Integration Metrics

| Metric Name | Type | Labels | Description |
|-------------|------|--------|-------------|
| `consolidation_engine_decision_engine_triggers_total` | Counter | None | Triggers received from Decision Engine |
| `consolidation_engine_placement_notifications_total` | Counter | None | Placement notifications received |

**Example Queries:**
```promql
# Trigger rate
rate(consolidation_engine_decision_engine_triggers_total[5m])

# Placement notification rate
rate(consolidation_engine_placement_notifications_total[5m])

# Notification flow efficiency
rate(consolidation_engine_placement_notifications_total[5m]) /
rate(decision_engine_consolidation_notifications_total[5m])
```

---

### Sustainability Signals

**Service:** `sustainability-signals` (gRPC port 50053, metrics port 9001)
**Source:** `pkg/sustainability_signals/server.py`

Provides carbon intensity and thermal data to other services.

#### RPC Performance Metrics

| Metric Name | Type | Labels | Description |
|-------------|------|--------|-------------|
| `sustainability_signals_rpc_requests_total` | Counter | `method` | Total RPC requests by method |
| `sustainability_signals_rpc_latency_seconds` | Histogram | `method` | RPC latency by method |
| `sustainability_signals_rpc_errors_total` | Counter | `method`, `error_type` | RPC errors by type |

**Methods:** `GetCarbonIntensity`, `GetThermalData`
**Error Types:** `invalid_location`, `internal_error`

**Example Queries:**
```promql
# Request rate by method
sum by (method) (rate(sustainability_signals_rpc_requests_total[5m]))

# P95 latency
histogram_quantile(0.95,
  sum by (le, method) (rate(sustainability_signals_rpc_latency_seconds_bucket[5m]))
)

# Error rate by type
sum by (error_type) (rate(sustainability_signals_rpc_errors_total[5m]))
```

---

### Power Management Service

**Service:** `power-management-service` (REST API port 8000, metrics at `/metrics`)
**Source:** `pkg/power_management_service/main.py`, `pkg/power_management_service/dependencies.py`

Manages node power states via IPMI/BMC (simulated in development).

#### Power Action Metrics

| Metric Name | Type | Labels | Description |
|-------------|------|--------|-------------|
| `pms_actions_total` | Counter | `action`, `status` | Power control actions executed |

**Actions:** `power_on`, `power_off`
**Status:** `success`, `error`, `skipped`

**Example Queries:**
```promql
# Action rate
rate(pms_actions_total[5m])

# Actions by type
sum by (action) (pms_actions_total)

# Success rate
sum(pms_actions_total{status="success"}) /
sum(pms_actions_total) * 100

# Power-on operations per hour
increase(pms_actions_total{action="power_on"}[1h])
```

#### Node State Metrics

| Metric Name | Type | Labels | Description |
|-------------|------|--------|-------------|
| `pms_nodes_total` | Gauge | None | Total number of registered nodes |
| `pms_nodes_running` | Gauge | None | Number of nodes in running state |
| `pms_nodes_stopped` | Gauge | None | Number of nodes in stopped state |

**Example Queries:**
```promql
# Total nodes
pms_nodes_total

# Running vs stopped distribution
pms_nodes_running
pms_nodes_stopped

# Percentage of nodes running
(pms_nodes_running / pms_nodes_total) * 100
```

---

### GreenScale Exporter

**Service:** `greenscale-exporter` (standalone, port 9100)
**Source:** `monitoring/greenscale_exporter.py`

Custom exporter that scrapes etcd for node and HVAC zone data and exposes comprehensive GreenScale-specific metrics.

#### HVAC Zone Metrics

| Metric Name | Type | Labels | Description |
|-------------|------|--------|-------------|
| `greenscale_hvac_temperature_celsius` | Gauge | `zone_id`, `location` | Current temperature in HVAC zone |
| `greenscale_hvac_humidity_percent` | Gauge | `zone_id`, `location` | Current humidity percentage |
| `greenscale_hvac_energy_consumption_kwh` | Gauge | `zone_id`, `location` | Energy consumption of HVAC system |
| `greenscale_hvac_cooling_efficiency` | Gauge | `zone_id` | HVAC cooling efficiency ratio |

**Example Queries:**
```promql
# Temperature by zone
avg by (zone_id) (greenscale_hvac_temperature_celsius)

# Zones exceeding temperature threshold
count(greenscale_hvac_temperature_celsius > 28)

# Total HVAC energy consumption
sum(greenscale_hvac_energy_consumption_kwh)

# Average humidity
avg(greenscale_hvac_humidity_percent)

# Efficiency by zone
avg by (zone_id) (greenscale_hvac_cooling_efficiency)
```

#### Node Power Management Metrics

| Metric Name | Type | Labels | Description |
|-------------|------|--------|-------------|
| `greenscale_node_power_state` | Gauge | `node_id`, `zone`, `vm_name` | Node power state (0=off, 1=on, 2=standby) |
| `greenscale_node_power_consumption_watts` | Gauge | `node_id`, `zone` | Current power consumption in watts |
| `greenscale_node_cpu_cores_total` | Gauge | `node_id` | Total CPU cores available |
| `greenscale_node_memory_gb_total` | Gauge | `node_id` | Total memory in GB |
| `greenscale_node_cpu_utilization_percent` | Gauge | `node_id`, `zone` | CPU utilization percentage (0-100) |
| `greenscale_node_memory_utilization_percent` | Gauge | `node_id`, `zone` | Memory utilization percentage (0-100) |

**Example Queries:**
```promql
# Node power state distribution
count by (value) (greenscale_node_power_state)

# Total power consumption (in kW)
sum(greenscale_node_power_consumption_watts{power_state="1"}) / 1000

# Power consumption by zone
sum by (zone) (greenscale_node_power_consumption_watts)

# Total cluster capacity
sum(greenscale_node_cpu_cores_total)
sum(greenscale_node_memory_gb_total)

# Per-node CPU utilization
avg by (node_id) (greenscale_node_cpu_utilization_percent)

# Average cluster utilization
avg(greenscale_node_cpu_utilization_percent)
avg(greenscale_node_memory_utilization_percent)
```

#### Environmental Metrics

| Metric Name | Type | Labels | Description |
|-------------|------|--------|-------------|
| `greenscale_carbon_intensity_gco2_kwh` | Gauge | `location`, `provider` | Current carbon intensity (gCO2/kWh) |
| `greenscale_total_energy_consumption_kwh` | Gauge | `cluster` | Total cluster energy consumption |
| `greenscale_energy_savings_kwh_total` | Counter | `strategy` | Total energy saved (by strategy) |

**Example Queries:**
```promql
# Current carbon intensity
greenscale_carbon_intensity_gco2_kwh

# Carbon intensity by location
avg by (location) (greenscale_carbon_intensity_gco2_kwh)

# Total cluster energy consumption
greenscale_total_energy_consumption_kwh

# Energy savings rate
rate(greenscale_energy_savings_kwh_total[1h])

# Total savings by strategy
sum by (strategy) (greenscale_energy_savings_kwh_total)
```

---

## Standard Metrics

All Python-based services automatically expose standard Prometheus metrics via `prometheus_client`.

### Process Metrics

| Metric Name | Type | Description |
|-------------|------|-------------|
| `process_resident_memory_bytes` | Gauge | Service memory usage |
| `process_cpu_seconds_total` | Counter | CPU time consumed by process |
| `process_open_fds` | Gauge | Number of open file descriptors |
| `process_start_time_seconds` | Gauge | Unix timestamp of process start |

**Example Queries:**
```promql
# Memory usage by service
process_resident_memory_bytes{namespace="greenscale"}

# Memory usage in MB
process_resident_memory_bytes{namespace="greenscale"} / 1024 / 1024

# CPU usage rate
rate(process_cpu_seconds_total{namespace="greenscale"}[5m])

# Process uptime
(time() - process_start_time_seconds{namespace="greenscale"}) / 3600
```

### Python Runtime Metrics

| Metric Name | Type | Description |
|-------------|------|-------------|
| `python_gc_collections_total` | Counter | Garbage collection counts by generation |
| `python_gc_objects_collected_total` | Counter | Objects collected by GC |
| `python_gc_objects_uncollectable_total` | Counter | Uncollectable objects found |

**Example Queries:**
```promql
# GC rate by generation
rate(python_gc_collections_total[5m])

# Objects collected per GC
rate(python_gc_objects_collected_total[5m]) /
rate(python_gc_collections_total[5m])
```

---

## Infrastructure Metrics

These metrics come from the `kube-prometheus-stack` (Prometheus Operator, node-exporter, kube-state-metrics).

### Node Exporter Metrics

| Metric Name | Type | Description |
|-------------|------|-------------|
| `node_cpu_seconds_total` | Counter | CPU time by mode |
| `node_memory_MemTotal_bytes` | Gauge | Total memory |
| `node_memory_MemAvailable_bytes` | Gauge | Available memory |
| `node_disk_io_time_seconds_total` | Counter | Disk I/O time |
| `node_network_receive_bytes_total` | Counter | Network bytes received |
| `node_network_transmit_bytes_total` | Counter | Network bytes transmitted |

**Example Queries:**
```promql
# Node CPU utilization
1 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[5m]))

# Node memory utilization
1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)

# Disk I/O rate
rate(node_disk_io_time_seconds_total[5m])

# Network throughput (ingress)
rate(node_network_receive_bytes_total[5m])

# Network throughput (egress)
rate(node_network_transmit_bytes_total[5m])
```

### kube-state-metrics

| Metric Name | Type | Description |
|-------------|------|-------------|
| `kube_pod_status_phase` | Gauge | Pod status by phase |
| `kube_pod_container_resource_requests` | Gauge | Pod resource requests |
| `kube_pod_container_resource_limits` | Gauge | Pod resource limits |
| `kube_node_status_condition` | Gauge | Node conditions |
| `kube_deployment_status_replicas` | Gauge | Deployment replica counts |

**Example Queries:**
```promql
# Running pods in greenscale namespace
count(kube_pod_status_phase{namespace="greenscale", phase="Running"})

# Total CPU requests
sum(kube_pod_container_resource_requests{resource="cpu", namespace="greenscale"})

# Pod restarts
rate(kube_pod_container_status_restarts_total{namespace="greenscale"}[1h])
```

---

## PromQL Query Library

### Service Health & Availability

```promql
# Service uptime (all GreenScale services)
up{namespace="greenscale"}

# Service availability percentage (1h)
avg_over_time(up{namespace="greenscale"}[1h]) * 100

# RPC error rate (Decision Engine)
sum(rate(decision_engine_rpc_errors_total[5m])) /
sum(rate(decision_engine_rpc_requests_total[5m])) * 100

# Services currently down
count(up{namespace="greenscale"} == 0)

# Time since service restart
(time() - process_start_time_seconds{namespace="greenscale"}) / 3600
```

### Performance Monitoring

```promql
# Request rate by service
sum by (job) (rate(decision_engine_rpc_requests_total[5m]))
sum by (job) (rate(consolidation_engine_rpc_requests_total[5m]))
sum by (job) (rate(sustainability_signals_rpc_requests_total[5m]))

# P50 latency (Decision Engine)
histogram_quantile(0.50,
  sum by (le, method) (rate(decision_engine_rpc_latency_seconds_bucket[5m]))
)

# P95 latency (Consolidation Engine)
histogram_quantile(0.95,
  sum by (le, method) (rate(consolidation_engine_rpc_latency_seconds_bucket[5m]))
)

# P99 latency (Sustainability Signals)
histogram_quantile(0.99,
  sum by (le, method) (rate(sustainability_signals_rpc_latency_seconds_bucket[5m]))
)

# Memory usage trend
process_resident_memory_bytes{namespace="greenscale"}

# Memory growth rate (MB/hour)
rate(process_resident_memory_bytes{namespace="greenscale"}[1h]) * 3600 / 1024 / 1024
```

### Energy & Sustainability

```promql
# Energy saved per hour
rate(consolidation_engine_energy_saved_kwh[1h])

# Daily energy savings
increase(consolidation_engine_energy_saved_kwh[24h])

# Cost savings rate ($/hour)
rate(consolidation_engine_cost_saved_usd[1h])

# Carbon intensity by location
avg by (location) (greenscale_carbon_intensity_gco2_kwh)

# HVAC efficiency by zone
avg by (zone_id) (greenscale_hvac_cooling_efficiency)

# Total HVAC energy consumption
sum(greenscale_hvac_energy_consumption_kwh)

# Carbon emissions (gCO2)
sum(greenscale_total_energy_consumption_kwh) *
avg(greenscale_carbon_intensity_gco2_kwh)

# Carbon savings (gCO2)
sum(increase(consolidation_engine_energy_saved_kwh[1h])) *
avg(greenscale_carbon_intensity_gco2_kwh)
```

### Cluster Resource Utilization

```promql
# Cluster CPU utilization (from Decision Engine)
decision_engine_cluster_cpu_utilization_ratio * 100

# Cluster memory utilization (from Consolidation Engine)
consolidation_engine_cluster_memory_utilization_ratio * 100

# Per-node CPU utilization (from GreenScale Exporter)
avg by (node_id) (greenscale_node_cpu_utilization_percent)

# Per-node memory utilization
avg by (node_id) (greenscale_node_memory_utilization_percent)

# Total cluster capacity
sum(greenscale_node_cpu_cores_total) # CPU cores
sum(greenscale_node_memory_gb_total) # Memory GB

# Available capacity
sum(greenscale_node_cpu_cores_total) *
(1 - avg(greenscale_node_cpu_utilization_percent) / 100)

# Nodes above 80% CPU utilization
count(greenscale_node_cpu_utilization_percent > 80)

# Nodes above 90% memory utilization
count(greenscale_node_memory_utilization_percent > 90)
```

### Consolidation Operations

```promql
# Consolidation success rate
sum(rate(consolidation_engine_consolidations_total{status="success"}[5m])) /
sum(rate(consolidation_engine_consolidations_total[5m])) * 100

# Consolidations per hour
increase(consolidation_engine_consolidations_total[1h])

# Failed consolidations
sum(rate(consolidation_engine_consolidations_failed_total[5m]))

# Failure rate by reason
sum by (reason) (rate(consolidation_engine_consolidations_failed_total[5m]))

# Nodes protected from consolidation (placement notifications)
increase(consolidation_engine_placement_notifications_total[1h])

# Average energy saved per consolidation
rate(consolidation_engine_energy_saved_kwh[1h]) /
rate(consolidation_engine_consolidations_total{status="success"}[1h])
```

### Power Management

```promql
# Node power state distribution
count by (value) (greenscale_node_power_state)
# 0=off, 1=on, 2=standby

# Total power consumption (kW)
sum(greenscale_node_power_consumption_watts) / 1000

# Power consumption by zone
sum by (zone) (greenscale_node_power_consumption_watts) / 1000

# Power actions by type
sum by (action) (rate(pms_actions_total[5m]))

# Power action success rate
sum(pms_actions_total{status="success"}) /
sum(pms_actions_total) * 100

# Power-on operations per hour
increase(pms_actions_total{action="power_on"}[1h])

# Power-off operations per hour
increase(pms_actions_total{action="power_off"}[1h])

# Average node power consumption
avg(greenscale_node_power_consumption_watts)

# Power usage effectiveness (PUE) approximation
sum(greenscale_total_energy_consumption_kwh) /
sum(greenscale_node_power_consumption_watts / 1000)
```

### HVAC & Thermal Monitoring

```promql
# Temperature by zone
avg by (zone_id) (greenscale_hvac_temperature_celsius)

# Maximum temperature across zones
max(greenscale_hvac_temperature_celsius)

# Zones exceeding temperature threshold
count(greenscale_hvac_temperature_celsius > 28)

# Temperature variance
max(greenscale_hvac_temperature_celsius) -
min(greenscale_hvac_temperature_celsius)

# Humidity by zone
avg by (zone_id) (greenscale_hvac_humidity_percent)

# Humidity range
max(greenscale_hvac_humidity_percent) -
min(greenscale_hvac_humidity_percent)

# Total HVAC energy consumption
sum(greenscale_hvac_energy_consumption_kwh)

# HVAC energy per zone
sum by (zone_id) (greenscale_hvac_energy_consumption_kwh)

# Average cooling efficiency
avg(greenscale_hvac_cooling_efficiency)
```

### Cross-Service Health Correlation

```promql
# Integration health matrix
consolidation_engine_integration_health

# Service communication patterns
rate(sustainability_signals_rpc_requests_total[5m])

# Placement notification flow efficiency
rate(consolidation_engine_placement_notifications_total[5m]) /
rate(decision_engine_consolidation_notifications_total[5m])

# End-to-end latency (Decision + Consolidation)
histogram_quantile(0.95,
  rate(decision_engine_rpc_latency_seconds_bucket[5m])
) +
histogram_quantile(0.95,
  rate(consolidation_engine_rpc_latency_seconds_bucket[5m])
)

# Services with unhealthy integrations
count(consolidation_engine_integration_health == 0)
```

### Alert Conditions

```promql
# High error rate (>5%)
rate(consolidation_engine_rpc_errors_total[5m]) > 0.05

# Service down
up{namespace="greenscale"} == 0

# High latency (>1s P95)
histogram_quantile(0.95,
  rate(decision_engine_rpc_latency_seconds_bucket[5m])
) > 1.0

# High temperature in HVAC zone
greenscale_hvac_temperature_celsius > 30

# Integration failure
consolidation_engine_integration_health{service="prometheus"} == 0

# Low consolidation success rate (<80%)
(sum(rate(consolidation_engine_consolidations_total{status="success"}[5m])) /
 sum(rate(consolidation_engine_consolidations_total[5m]))) < 0.8

# High cluster utilization (>90%)
decision_engine_cluster_cpu_utilization_ratio > 0.9

# Memory pressure
consolidation_engine_cluster_memory_utilization_ratio > 0.85

# High power consumption (>5kW)
sum(greenscale_node_power_consumption_watts) / 1000 > 5

# Excessive power actions
rate(pms_actions_total[5m]) > 10
```

---

## Dashboard Recommendations

### Dashboard 1: System Overview

**Purpose:** High-level health and status of all GreenScale services

**Panels:**
1. **Service Health Status** (table)
   - Query: `up{namespace="greenscale"}`
   - Shows which services are up/down

2. **Request Rates** (graph)
   - Queries:
     - `sum by (job) (rate(decision_engine_rpc_requests_total[5m]))`
     - `sum by (job) (rate(consolidation_engine_rpc_requests_total[5m]))`
     - `sum by (job) (rate(sustainability_signals_rpc_requests_total[5m]))`

3. **Error Rates** (graph)
   - Queries:
     - `sum(rate(decision_engine_rpc_errors_total[5m]))`
     - `sum(rate(consolidation_engine_rpc_errors_total[5m]))`
     - `sum(rate(sustainability_signals_rpc_errors_total[5m]))`

4. **Resource Utilization** (gauge)
   - CPU: `decision_engine_cluster_cpu_utilization_ratio * 100`
   - Memory: `consolidation_engine_cluster_memory_utilization_ratio * 100`

5. **Integration Health** (stat)
   - Query: `consolidation_engine_integration_health`
   - Thresholds: 0 = red, 1 = green

### Dashboard 2: Energy & Sustainability

**Purpose:** Track energy savings, carbon intensity, and environmental impact

**Panels:**
1. **Carbon Intensity Trends** (graph)
   - Query: `greenscale_carbon_intensity_gco2_kwh`

2. **Energy Savings Over Time** (graph)
   - Query: `increase(consolidation_engine_energy_saved_kwh[1h])`

3. **Cost Savings** (stat)
   - Total: `consolidation_engine_cost_saved_usd`
   - Rate: `rate(consolidation_engine_cost_saved_usd[1h])`

4. **HVAC Efficiency by Zone** (bar gauge)
   - Query: `avg by (zone_id) (greenscale_hvac_cooling_efficiency)`

5. **Power Consumption by Zone** (pie chart)
   - Query: `sum by (zone) (greenscale_node_power_consumption_watts)`

6. **Total Cluster Energy** (stat)
   - Query: `greenscale_total_energy_consumption_kwh`

7. **Carbon Emissions vs Savings** (graph)
   - Emissions: `sum(greenscale_total_energy_consumption_kwh) * avg(greenscale_carbon_intensity_gco2_kwh)`
   - Savings: `sum(increase(consolidation_engine_energy_saved_kwh[1h])) * avg(greenscale_carbon_intensity_gco2_kwh)`

### Dashboard 3: Consolidation Operations

**Purpose:** Monitor consolidation engine performance and operations

**Panels:**
1. **Consolidation Rate** (graph)
   - Query: `rate(consolidation_engine_consolidations_total[5m])`

2. **Success/Failure Breakdown** (pie chart)
   - Success: `sum(consolidation_engine_consolidations_total{status="success"})`
   - Failed: `sum(consolidation_engine_consolidations_failed_total)`

3. **Nodes Protected** (stat)
   - Query: `increase(consolidation_engine_placement_notifications_total[1h])`

4. **Energy Saved per Consolidation** (graph)
   - Query: `rate(consolidation_engine_energy_saved_kwh[1h]) / rate(consolidation_engine_consolidations_total{status="success"}[1h])`

5. **Historical Consolidation Patterns** (heatmap)
   - Query: `increase(consolidation_engine_consolidations_total[1h])`

6. **Failure Reasons** (bar chart)
   - Query: `sum by (reason) (consolidation_engine_consolidations_failed_total)`

### Dashboard 4: Performance & SLOs

**Purpose:** Track latency, throughput, and service-level objectives

**Panels:**
1. **RPC Latency Percentiles** (graph)
   - P50: `histogram_quantile(0.50, rate(decision_engine_rpc_latency_seconds_bucket[5m]))`
   - P95: `histogram_quantile(0.95, rate(decision_engine_rpc_latency_seconds_bucket[5m]))`
   - P99: `histogram_quantile(0.99, rate(decision_engine_rpc_latency_seconds_bucket[5m]))`

2. **Request Throughput** (graph)
   - Query: `sum by (method) (rate(consolidation_engine_rpc_requests_total[5m]))`

3. **Error Rates and Types** (graph)
   - Query: `sum by (error_type) (rate(consolidation_engine_rpc_errors_total[5m]))`

4. **Service-to-Service Call Patterns** (graph)
   - Decision → Signals: `rate(sustainability_signals_rpc_requests_total[5m])`
   - Decision → Consolidation: `rate(decision_engine_consolidation_notifications_total[5m])`

5. **Memory Usage** (graph)
   - Query: `process_resident_memory_bytes{namespace="greenscale"} / 1024 / 1024`

6. **CPU Usage** (graph)
   - Query: `rate(process_cpu_seconds_total{namespace="greenscale"}[5m])`

### Dashboard 5: Infrastructure Health

**Purpose:** Monitor nodes, power states, and infrastructure metrics

**Panels:**
1. **Node Power States** (stat)
   - Running: `count(greenscale_node_power_state == 1)`
   - Stopped: `count(greenscale_node_power_state == 0)`
   - Standby: `count(greenscale_node_power_state == 2)`

2. **Per-Node Resource Utilization** (table)
   - CPU: `avg by (node_id) (greenscale_node_cpu_utilization_percent)`
   - Memory: `avg by (node_id) (greenscale_node_memory_utilization_percent)`

3. **HVAC Zone Temperatures** (graph)
   - Query: `avg by (zone_id) (greenscale_hvac_temperature_celsius)`

4. **Power Consumption Trends** (graph)
   - Total: `sum(greenscale_node_power_consumption_watts) / 1000`
   - By zone: `sum by (zone) (greenscale_node_power_consumption_watts) / 1000`

5. **Node Capacity Metrics** (bar gauge)
   - CPU Cores: `sum by (node_id) (greenscale_node_cpu_cores_total)`
   - Memory GB: `sum by (node_id) (greenscale_node_memory_gb_total)`

6. **Power Management Actions** (graph)
   - Query: `sum by (action) (rate(pms_actions_total[5m]))`

---

## Metrics Quick Reference

### Decision Engine Quick Ref

| Metric | Type | Use Case |
|--------|------|----------|
| `decision_engine_rpc_requests_total` | Counter | Request volume tracking |
| `decision_engine_rpc_latency_seconds` | Histogram | Performance SLOs |
| `decision_engine_cluster_cpu_utilization_ratio` | Gauge | Capacity planning |
| `decision_engine_last_carbon_g_per_kwh` | Gauge | Sustainability monitoring |
| `decision_engine_consolidation_notifications_total` | Counter | Integration health |

### Consolidation Engine Quick Ref

| Metric | Type | Use Case |
|--------|------|----------|
| `consolidation_engine_consolidations_total` | Counter | Operations tracking |
| `consolidation_engine_energy_saved_kwh` | Counter | Energy efficiency |
| `consolidation_engine_cost_saved_usd` | Counter | Cost optimization |
| `consolidation_engine_integration_health` | Gauge | Dependency monitoring |
| `consolidation_engine_rpc_latency_seconds` | Histogram | Performance tracking |

### Power Management Quick Ref

| Metric | Type | Use Case |
|--------|------|----------|
| `pms_actions_total` | Counter | Power control tracking |
| `pms_nodes_running` | Gauge | Node availability |
| `pms_nodes_stopped` | Gauge | Idle capacity |

### GreenScale Exporter Quick Ref

| Metric | Type | Use Case |
|--------|------|----------|
| `greenscale_hvac_temperature_celsius` | Gauge | Thermal monitoring |
| `greenscale_node_power_consumption_watts` | Gauge | Power tracking |
| `greenscale_carbon_intensity_gco2_kwh` | Gauge | Carbon awareness |
| `greenscale_energy_savings_kwh_total` | Counter | Efficiency gains |

---

## Best Practices

### Query Optimization

1. **Use recording rules** for expensive queries that are used frequently
2. **Limit cardinality** by avoiding high-cardinality labels
3. **Use appropriate time ranges** (shorter for real-time, longer for trends)
4. **Aggregate before rate** for efficiency: `sum(rate(...))` not `rate(sum(...))`

### Alert Configuration

1. **Use multiple severity levels**: Critical, Warning, Info
2. **Set appropriate thresholds** based on baseline behavior
3. **Include runbook links** in alert annotations
4. **Test alerts** in staging before production

### Dashboard Design

1. **Group related metrics** together
2. **Use consistent color schemes** across dashboards
3. **Include context** with annotations and descriptions
4. **Set appropriate refresh intervals** (10s-1m for real-time, 5m+ for historical)

---

## Accessing Metrics

### Port-forward Prometheus

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring \
  port-forward svc/monitoring-kube-prometheus-prometheus 9090:9090
```

Access at: http://localhost:9090

### Port-forward Grafana

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring \
  port-forward svc/monitoring-grafana 3000:80
```

Access at: http://localhost:3000
Default credentials: `admin` / `prom-operator`

### Retrieve Grafana Password

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring \
  get secret monitoring-grafana \
  -o jsonpath="{.data.admin-password}" | base64 -d
```

---

## Troubleshooting

### No Metrics Appearing

1. Check ServiceMonitor is deployed: `kubectl get servicemonitor -n greenscale`
2. Verify Prometheus targets: http://localhost:9090/targets
3. Check service pods are exposing metrics port
4. Verify labels match ServiceMonitor selectors

### Metric Gaps or Missing Data

1. Check scrape interval (default: 30s)
2. Verify service hasn't restarted (Counter reset)
3. Check Prometheus storage retention
4. Look for errors in Prometheus logs

### High Cardinality Issues

1. Review label usage in custom metrics
2. Avoid dynamic label values (timestamps, UUIDs)
3. Use relabeling to drop high-cardinality labels
4. Consider using recording rules to pre-aggregate

---

## Related Documentation

- [SETUP.md](./SETUP.md) - Full cluster setup guide
- [deploy/monitoring/servicemonitors.yaml](../deploy/monitoring/servicemonitors.yaml) - ServiceMonitor definitions
- [monitoring/grafana-dashboard.json](../monitoring/grafana-dashboard.json) - Existing Grafana dashboard
- [CLAUDE.md](../CLAUDE.md) - Project architecture overview

---

**Last Updated:** 2025-11-10
**Maintainer:** GreenScale Team
