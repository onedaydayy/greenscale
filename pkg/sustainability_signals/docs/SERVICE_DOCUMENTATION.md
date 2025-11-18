# Sustainability Signals - Technical Documentation

## Service Overview

**Service Name**: Sustainability Signals
**Type**: gRPC Server
**Language**: Python 3.11+
**gRPC Port**: 50053
**Metrics Port**: 9001 (Prometheus)
**Namespace**: `greenscale`

### Purpose

Sustainability Signals is the **environmental data aggregation service** that provides real-time carbon intensity and thermal data to enable carbon-aware and thermal-aware scheduling decisions across the GreenScale platform.

### Core Responsibilities

1. **Carbon Intensity Provision**: Fetch real-time grid carbon emissions from WattTime API
2. **Thermal Data Provision**: Retrieve HVAC zone temperature/humidity from etcd
3. **Data Caching**: Cache carbon intensity for 10 minutes to avoid API rate limits
4. **Energy Monitoring**: Aggregate cluster power consumption from Prometheus
5. **Fallback Handling**: Provide regional default values when external sources unavailable
6. **Metrics Export**: Expose comprehensive Prometheus metrics for monitoring

---

## System Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    Sustainability Signals Service                       │
│                         Port: 50053 (gRPC)                              │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ┌──────────────────────┐        ┌─────────────────────────────┐      │
│  │  WattTime Provider   │        │  Etcd Thermal Provider      │      │
│  │  (carbon_provider.py)│        │  (thermal_provider.py)      │      │
│  │  ▪ API credentials   │        │  ▪ etcd client              │      │
│  │  ▪ 10-min cache      │        │  ▪ Query /greenscale/       │      │
│  │  ▪ Fallback defaults │        │    hvac_zones/{zone_id}     │      │
│  └──────────────────────┘        └─────────────────────────────┘      │
│          │                                    │                         │
│          │                                    │                         │
│          ▼                                    ▼                         │
│  ┌──────────────────────────────────────────────────────────────┐     │
│  │         SustainabilitySignalsServicer (server.py)            │     │
│  │  ▪ GetCarbonIntensity(LocationRequest)                       │     │
│  │  ▪ GetThermalData(ZoneRequest)                               │     │
│  └──────────────────────────────────────────────────────────────┘     │
└─────────────────────────────────────────────────────────────────────────┘
```

### Communication Patterns

| Direction | Protocol | Endpoint | Purpose |
|-----------|----------|----------|---------|
| **Inbound** | gRPC | `:50053` | Carbon/thermal data requests |
| **Inbound** | HTTP | `:9001/metrics` | Prometheus metrics scrape |
| **Outbound** | HTTP | `api2.watttime.org` | WattTime carbon intensity API |
| **Outbound** | etcd v3 | `etcd.datastore.svc:2379` | Read HVAC zone data |
| **Outbound** | HTTP | `prometheus.monitoring.svc:9090` | Query cluster power metrics |

---

## API Specifications

### gRPC API (signals.proto)

#### Service Definition

```protobuf
service SustainabilitySignals {
  rpc GetCarbonIntensity (LocationRequest) returns (CarbonIntensityResponse);
  rpc GetThermalData (ZoneRequest) returns (ThermalDataResponse);
}
```

#### GetCarbonIntensity RPC

**Request: `LocationRequest`**

```protobuf
message LocationRequest {
  string location = 1;  // Country/region code (e.g., "US", "GB", "SG")
}
```

**Response: `CarbonIntensityResponse`**

```protobuf
message CarbonIntensityResponse {
  double grams_co2_per_kwh = 1;  // Carbon intensity (gCO2/kWh)
  string source = 2;             // Data source ("watttime", "fallback")
}
```

**Example**:
```json
{
  "grams_co2_per_kwh": 385.2,
  "source": "watttime"
}
```

#### GetThermalData RPC

**Request: `ZoneRequest`**

```protobuf
message ZoneRequest {
  string zone = 1;  // HVAC zone ID (e.g., "hvac-zone-1", "default")
}
```

**Response: `ThermalDataResponse`**

```protobuf
message ThermalDataResponse {
  double temperature_c = 1;      // Temperature (Celsius)
  double humidity_percent = 2;    // Humidity (%)
  string source = 3;             // Data source ("bms-data-feeder")
}
```

**Example**:
```json
{
  "temperature_c": 20.5,
  "humidity_percent": 45.2,
  "source": "bms-data-feeder"
}
```

---

## Configuration

### Environment Variables

| Variable | Type | Default | Required | Description |
|----------|------|---------|----------|-------------|
| `PORT` | int | `50053` | No | gRPC server port |
| `METRICS_PORT` | int | `9001` | No | Prometheus metrics HTTP port |
| `ETCD_ENDPOINTS` | string | `etcd.datastore.svc.cluster.local:2379` | Yes | etcd server address |
| `WATTTIME_USERNAME` | string | - | No | WattTime API username (optional, enables real API) |
| `WATTTIME_PASSWORD` | string | - | No | WattTime API password (optional, enables real API) |
| `PROMETHEUS_BASE_URL` | string | `http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090` | No | Prometheus API endpoint |
| `ENERGY_UPDATE_INTERVAL` | int | `30` | No | Energy metrics update frequency (seconds) |

### Carbon Intensity Fallback Values

When WattTime API is unavailable or credentials not provided:

| Location | Default gCO2/kWh | Based On |
|----------|------------------|----------|
| `US` / `US-CA` / `CAISO_NORTH` | 408 | California annual average |
| `GB` | 228 | UK grid average |
| `SG` | 400 | Singapore grid average |
| `FR` | 91 | France (nuclear-heavy) |
| Other | 300 | Global average |

---

## Data Flow

### Carbon Intensity Flow

```
┌─────────────────────────────────────────────────────────────────────────┐
│ 1. Client Request (Decision/Consolidation Engine)                       │
│    LocationRequest(location="US")                                       │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ gRPC: GetCarbonIntensity
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 2. Check Cache (WattTimeProvider)                                       │
│    - Cache key: location (e.g., "US")                                   │
│    - Cache TTL: 10 minutes (600 seconds)                                │
│    - If cached AND fresh: return cached value                           │
│    - If stale: proceed to fetch from API                                │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ Cache miss or stale
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 3. Authenticate with WattTime (if credentials provided)                 │
│    POST https://api2.watttime.org/v2/login                              │
│    Headers: {Authorization: Basic base64(username:password)}            │
│    Response: {token: "jwt-token-here"}                                  │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ token (valid for 30 minutes)
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 4. Query Carbon Intensity                                               │
│    GET https://api2.watttime.org/v2/index                               │
│    Headers: {Authorization: Bearer <token>}                             │
│    Query: {ba: <location>}  # BA = Balancing Authority                  │
│    Response: {moer: 385.2, ...}  # MOER = Marginal Emissions Rate       │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ moer (gCO2/kWh)
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 5. Update Cache & Metrics                                               │
│    - Store in cache: {location: (moer, timestamp)}                      │
│    - Update Prometheus:                                                 │
│      CARBON_INTENSITY.labels(location, provider="watttime").set(moer)   │
│    - Log: "Carbon intensity for {location}: {moer} gCO2/kWh"            │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ Response
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 6. Return Response                                                      │
│    CarbonIntensityResponse(grams_co2_per_kwh=385.2, source="watttime") │
└─────────────────────────────────────────────────────────────────────────┘

**Fallback Flow (No WattTime credentials)**:
  → Skip steps 3-4
  → Return location-based default (e.g., US → 408 gCO2/kWh)
  → source = "fallback"
```

### Thermal Data Flow

```
┌─────────────────────────────────────────────────────────────────────────┐
│ 1. Client Request (Decision/Consolidation Engine)                       │
│    ZoneRequest(zone="hvac-zone-1")                                      │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ gRPC: GetThermalData
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 2. Query etcd for HVAC Zone Data                                        │
│    key = f"/greenscale/hvac_zones/{zone_id}"                            │
│    GET /greenscale/hvac_zones/hvac-zone-1                               │
│    Response (JSON):                                                     │
│      {                                                                  │
│        "zone_id": "hvac-zone-1",                                        │
│        "current_temperature_c": 20.5,                                   │
│        "current_humidity_percent": 45.2,                                │
│        "base_temperature_c": 20.0,                                      │
│        ...                                                              │
│      }                                                                  │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ zone_data (parsed JSON)
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 3. Extract Fields                                                       │
│    temperature = zone_data["current_temperature_c"]  # 20.5             │
│    humidity = zone_data["current_humidity_percent"]  # 45.2             │
│    source = "bms-data-feeder"  # Data populated by BMS Data Feeder      │
└─────────────────────────────────────────────────────────────────────────┘
           │
           │ Response
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 4. Return Response                                                      │
│    ThermalDataResponse(temperature_c=20.5, humidity_percent=45.2,       │
│                         source="bms-data-feeder")                       │
└─────────────────────────────────────────────────────────────────────────┘

**Fallback Flow (Zone not found in etcd)**:
  → Return default values: temperature=22.0°C, humidity=50.0%
  → source = "fallback"
```

---

## Prometheus Metrics

### Exposed Metrics

Available at `:9001/metrics`:

#### RPC Metrics

```prometheus
# Total RPC requests
sustainability_signals_rpc_requests_total{method="GetCarbonIntensity"} 1234
sustainability_signals_rpc_requests_total{method="GetThermalData"} 567

# RPC latency histogram
sustainability_signals_rpc_latency_seconds_bucket{method="GetCarbonIntensity",le="0.1"} 1200
sustainability_signals_rpc_latency_seconds_sum{method="GetCarbonIntensity"} 45.3
sustainability_signals_rpc_latency_seconds_count{method="GetCarbonIntensity"} 1234

# RPC errors
sustainability_signals_rpc_errors_total{method="GetCarbonIntensity",error_type="watttime_api_failed"} 5
```

#### Environmental Metrics

```prometheus
# Current carbon intensity (gCO2/kWh)
greenscale_carbon_intensity_gco2_kwh{location="US",provider="watttime"} 385.2
greenscale_carbon_intensity_gco2_kwh{location="GB",provider="fallback"} 228.0

# Total cluster energy consumption (kW instantaneous)
greenscale_total_energy_consumption_kwh{cluster="greenscale"} 0.227
```

---

## Deployment

### Kubernetes Deployment

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: sustainability-signals
  namespace: greenscale
spec:
  replicas: 1
  template:
    spec:
      containers:
      - name: sustainability-signals
        image: greenscale/sustainability-signals:dev
        ports:
        - containerPort: 50053
          name: grpc
        - containerPort: 9001
          name: metrics
        env:
        - name: ETCD_ENDPOINTS
          value: "etcd.datastore.svc.cluster.local:2379"
        - name: WATTTIME_USERNAME
          valueFrom:
            secretKeyRef:
              name: watttime-credentials
              key: username
              optional: true
        - name: WATTTIME_PASSWORD
          valueFrom:
            secretKeyRef:
              name: watttime-credentials
              key: password
              optional: true
```

---

## Testing

### gRPC Testing with grpcurl

```bash
# Test carbon intensity
grpcurl -plaintext -d '{"location":"US"}' localhost:50053 \
  sustainabilitysignals.SustainabilitySignals/GetCarbonIntensity

# Expected:
{
  "gramsCo2PerKwh": 408,
  "source": "fallback"
}

# Test thermal data
grpcurl -plaintext -d '{"zone":"hvac-zone-1"}' localhost:50053 \
  sustainabilitysignals.SustainabilitySignals/GetThermalData

# Expected:
{
  "temperatureC": 20.5,
  "humidityPercent": 45.2,
  "source": "bms-data-feeder"
}
```

---

## Troubleshooting

### WattTime API Authentication Fails

**Error**: "Authentication failed with WattTime API"

**Diagnosis**:
```bash
# Check credentials
kubectl -n greenscale get secret watttime-credentials -o yaml

# Test manually
curl -u $USERNAME:$PASSWORD https://api2.watttime.org/v2/login
```

**Solution**:
- Verify credentials are correct
- Check WattTime account is active
- Service falls back to regional defaults if authentication fails

---

### No Thermal Data Available

**Error**: Returns default values (22°C, 50%) for all zones

**Diagnosis**:
```bash
# Check if BMS Data Feeder is running
kubectl -n greenscale get pods -l app=bms-data-feeder

# Query etcd directly
etcdctl get --prefix /greenscale/hvac_zones/
```

**Solution**:
- Ensure BMS Data Feeder is running and updating etcd
- Verify etcd connectivity
- Check zone IDs match between services

---

## Related Documentation

- **Main README**: `pkg/sustainability_signals/README.md`
- **BMS Data Feeder**: `pkg/bms_data_feeder/README.md`
- **Decision Engine**: `pkg/decision_engine/README.md`
- **WattTime API Docs**: https://www.watttime.org/api-documentation
