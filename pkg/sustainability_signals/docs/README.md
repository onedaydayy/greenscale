# Sustainability Signals Service

Provides real-time sustainability data (carbon intensity and HVAC thermal data) for energy-aware scheduling and consolidation decisions in the GreenScale platform.

## Quick Start

```bash
# Port-forward gRPC service
kubectl -n greenscale port-forward svc/sustainability-signals 50053:50053

# Test carbon intensity query
grpcurl -plaintext -d '{"location":"US-CA"}' localhost:50053 \
  sustainabilitysignals.SustainabilitySignals/GetCarbonIntensity

# Test thermal data query
grpcurl -plaintext -d '{"zone":"z0"}' localhost:50053 \
  sustainabilitysignals.SustainabilitySignals/GetThermalData
```

## Features

- **Carbon Intensity**: Real-time grid carbon intensity (gCO2/kWh) from WattTime API with 10-minute caching
- **Thermal Data**: HVAC zone temperature/humidity from etcd (populated by BMS Data Feeder)
- **Total Energy**: Aggregated cluster power consumption from Prometheus
- **Fallback Values**: Graceful degradation when external services unavailable
- **Prometheus Metrics**: Health monitoring and data quality metrics

## API Endpoints

### gRPC (Port 50053)

- `GetCarbonIntensity(location)` → Returns grams_co2_per_kwh
- `GetThermalData(zone)` → Returns temperature_c, humidity_percent

### HTTP (Port 9001)

- `/metrics` → Prometheus metrics

## Integration

**Clients:**
- Decision Engine (cost function calculation)
- Consolidation Engine (zone-aware consolidation)
- Predictive Scaling Engine (environmental feature inputs)

**Data Sources:**
- WattTime API (carbon intensity)
- etcd (HVAC zones via BMS Data Feeder)
- Prometheus (node power consumption)

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `GRPC_PORT` | `50053` | gRPC server port |
| `METRICS_PORT` | `9001` | Prometheus metrics port |
| `WATTTIME_USERNAME` | - | WattTime API username |
| `WATTTIME_PASSWORD` | - | WattTime API password |
| `WATTTIME_REGION` | `CAISO_NORTH` | Default grid region |
| `CARBON_CACHE_TTL_SECONDS` | `600` | Carbon data cache duration (10 min) |
| `ETCD_ENDPOINTS` | `etcd.datastore.svc.cluster.local:2379` | etcd connection |
| `DEFAULT_HVAC_ZONE` | `z0` | Fallback zone if not specified |

## Example Response

**Carbon Intensity:**
```json
{
  "grams_co2_per_kwh": 385.2,
  "source": "WattTime API"
}
```

**Thermal Data:**
```json
{
  "temperature_c": 23.5,
  "humidity_percent": 45.2,
  "source": "etcd"
}
```

## See Also

- [SERVICE_DOCUMENTATION.md](SERVICE_DOCUMENTATION.md) - Technical architecture and data flows
- [BMS Data Feeder](../bms_data_feeder/README.md) - Simulated HVAC data source
- [WattTime API](https://www.watttime.org/) - Carbon intensity data provider
