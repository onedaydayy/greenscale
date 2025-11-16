# Sustainability Signals Service

## 🆕 BMS Data Feeder Service

### Overview

The **BMS Data Feeder** is a fake Building Management System that continuously generates realistic HVAC zone thermal data and pushes it to etcd. The `sustainability_signals` service then reads this data via `thermal_provider.py`.

### Features

- ✅ **Realistic Simulation**: Time-of-day variations, gradual drift, random fluctuations
- ✅ **Multiple Zones**: Simulates 5 HVAC zones with different characteristics
- ✅ **Continuous Updates**: Pushes data to etcd every 30 seconds (configurable)
- ✅ **Prometheus Metrics**: Exposes zone temperature, humidity, and energy metrics
- ✅ **Integration**: Works seamlessly with existing `thermal_provider.py`

### Quick Start

```bash
# Terminal 1: Start etcd (if not already running)
docker run -d --name etcd -p 2379:2379 -p 2380:2380 \
  quay.io/coreos/etcd:latest \
  /usr/local/bin/etcd \
  --advertise-client-urls http://0.0.0.0:2379 \
  --listen-client-urls http://0.0.0.0:2379

# Terminal 2: Start BMS data feeder
cd pkg/sustainability_signals
python bms_data_feeder.py

# Terminal 3: Start sustainability signals service
python server.py

# Terminal 4: Test it
grpcurl -plaintext -d '{"zone":"z0"}' localhost:50053 SustainabilitySignals/GetThermalData
```

### Configuration

**Environment Variables:**

| Variable | Default | Description |
|----------|---------|-------------|
| `ETCD_ENDPOINTS` | `localhost:2379` | etcd server address |
| `UPDATE_INTERVAL_SECONDS` | `30` | How often to update zone data |
| `METRICS_PORT` | `9002` | Prometheus metrics port |

### HVAC Zones

The BMS feeder simulates 5 zones:

| Zone ID | Base Temp | Humidity | Energy | Purpose |
|---------|-----------|----------|--------|----------|
| `z0` | 22°C | 45% | 5.0 kWh | Optimal zone |
| `z1` | 24°C | 50% | 5.5 kWh | Slightly warm |
| `z2` | 21°C | 42% | 4.8 kWh | Cool zone |
| `z3` | 26°C | 55% | 6.5 kWh | Hot zone (avoid consolidation) |
| `z4` | 20°C | 40% | 4.5 kWh | Cold zone (good for consolidation) |

### Metrics

Access metrics at `http://localhost:9002/metrics`:

```
bms_feeder_updates_total{zone="z0"} 120
bms_feeder_zone_temperature_celsius{zone="z0"} 22.3
bms_feeder_zone_humidity_percent{zone="z0"} 46.2
bms_feeder_zone_energy_kwh{zone="z0"} 5.1
```

### Architecture

```
┌─────────────────────┐
│  BMS Data Feeder    │  (bms_data_feeder.py)
│  - Simulates zones  │
│  - Generates data   │
└──────────┬──────────┘
           │ Pushes data every 30s
           ▼
┌─────────────────────┐
│       etcd          │  (Key-Value Store)
│  /greenscale/       │
│    hvac_zones/z0    │
│    hvac_zones/z1    │
└──────────┬──────────┘
           │ Reads on demand
           ▼
┌─────────────────────┐
│ Sustainability      │  (server.py)
│ Signals Service     │
│  - thermal_provider │
└─────────────────────┘
           │ gRPC GetThermalData
           ▼
┌─────────────────────┐
│ Consolidation       │
│ Engine              │
└─────────────────────┘
```

---

The Sustainability Signals Service provides real-time marginal operating emissions rate (MOER) and thermal data for the GreenScale energy-aware scheduling system.

## Features

### Carbon Intensity Data (MOER - Marginal Operating Emissions Rate)
- **Real-time global grid data** from WattTime API
- **Supports 200+ countries** covering 99%+ of global electricity use
- **Grid-level precision** using latitude/longitude coordinates
- **TTL-based caching** (default: 10 minutes MOER, 24 hours region lookups)
- **Automatic token refresh** with 30-minute token expiration handling
- **Graceful degradation** with comprehensive fallback values

### Thermal/HVAC Data
- **Temperature and humidity** by HVAC zone
- **Energy consumption tracking** per zone
- **Realistic variations** with configurable variance ranges
- **etcd-backed storage** for zone configurations
- **Dynamic zone management** (add/update/delete zones at runtime)

## Getting Started

### 1. Register for a Free WattTime Account

1. Visit [https://docs.watttime.org/](https://docs.watttime.org/)
2. Follow the registration process (typically via API POST /register)
3. Save your username and password credentials

**Register via API:**
```bash
curl -X POST "https://api.watttime.org/register" \\
  -H "Content-Type: application/json" \\
  -d '{
    "username": "your_username",
    "password": "your_password",
    "email": "your@email.com",
    "org": "your_organization"
  }'
```

### 2. Configure the Secret

Update the Kubernetes Secret with your WattTime credentials:

```bash
# Edit the Secret in deploy/k8s/k8s-greenscale.yaml
# Replace REPLACE_WITH_YOUR_WATTTIME_USERNAME and REPLACE_WITH_YOUR_WATTTIME_PASSWORD
```

Or create the Secret directly:

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml create secret generic sustainability-signals-secrets \\
  --from-literal=watttime-username=YOUR_USERNAME \\
  --from-literal=watttime-password=YOUR_PASSWORD \\
  -n greenscale
```

### 3. Initialize HVAC Zones

Before deploying the service, populate etcd with HVAC zone configurations:

```bash
# Port-forward to etcd (in a separate terminal)
kubectl --kubeconfig k3s-kubeconfig.yaml -n datastore port-forward svc/etcd 2379:2379

# Run the initialization script
cd pkg/sustainability_signals
python init_hvac_zones.py --etcd-endpoints localhost:2379

# Example output:
# [INFO] Connecting to etcd at localhost:2379
# [INFO] Successfully connected to etcd at localhost:2379
# [INFO] Initializing 6 HVAC zones...
#   ✓ Created zone: datacenter-a-cold-aisle (18.0°C, 40.0% RH, 8.5 kWh)
#   ✓ Created zone: datacenter-a-hot-aisle (28.0°C, 35.0% RH, 4.2 kWh)
#   ...
# [INFO] ✓ HVAC zone initialization complete!
```

### 4. Build and Deploy

```bash
# Build the Docker image
docker build -t greenscale/sustainability-signals:dev pkg/sustainability_signals

# Load into k3s (if using Multipass)
docker save greenscale/sustainability-signals:dev | gzip > sustainability-signals.tar.gz
multipass transfer sustainability-signals.tar.gz k3s-master:
multipass exec k3s-master -- sudo ctr -n k8s.io images import sustainability-signals.tar.gz

# Deploy to Kubernetes
kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/k8s-greenscale.yaml
```

### 5. Verify Deployment

```bash
# Check pod status
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale get pods -l app=sustainability-signals

# Check logs
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale logs -l app=sustainability-signals -f

# Expected log output:
# INFO:root:Connecting to etcd at etcd.datastore.svc.cluster.local:2379
# INFO:root:Successfully connected to etcd at etcd.datastore.svc.cluster.local:2379
# INFO:root:WattTimeProvider initialized with MOER cache TTL: 600s, region cache TTL: 86400s
# INFO:root:EtcdThermalProvider initialized
# INFO:root:SustainabilitySignalsServicer initialized with real providers
# INFO:root:SustainabilitySignals metrics server on :9000
# INFO:root:Sustainability Signals gRPC server listening on port 50053
# INFO:root:Server started successfully, waiting for requests...
```

## Testing the Service

### Port-Forward the Service

First, port-forward the sustainability-signals service to your local machine:

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale port-forward svc/sustainability-signals 50053:50053
```

### Option 1: Using grpcurl (Recommended)

Test the carbon intensity endpoint:

```bash
grpcurl -plaintext -proto pkg/sustainability_signals/signals.proto -d '{"location": "US"}' localhost:50053 sustainabilitysignals.SustainabilitySignals/GetCarbonIntensity
```

Expected output:
```json
{
  "gramsCo2PerKwh": 408.23,
  "source": "watttime-api"
}
```

Test the thermal data endpoint for different HVAC zones:

```bash
# Test datacenter cold aisle
grpcurl -plaintext -proto pkg/sustainability_signals/signals.proto -d '{"zone": "datacenter-a-cold-aisle"}' localhost:50053 sustainabilitysignals.SustainabilitySignals/GetThermalData

# Test datacenter zone 1
grpcurl -plaintext -proto pkg/sustainability_signals/signals.proto -d '{"zone": "datacenter-b-zone-1"}' localhost:50053 sustainabilitysignals.SustainabilitySignals/GetThermalData

# Test edge server room
grpcurl -plaintext -proto pkg/sustainability_signals/signals.proto -d '{"zone": "edge-server-room"}' localhost:50053 sustainabilitysignals.SustainabilitySignals/GetThermalData
```

Expected output:
```json
{
  "temperatureC": 18.5,
  "humidityPercent": 41.2,
  "source": "etcd"
}
```

### Option 2: Using Python gRPC Client

Create a test gRPC client:

```python
import grpc
import signals_pb2
import signals_pb2_grpc

# Connect to service
channel = grpc.insecure_channel('localhost:50053')
stub = signals_pb2_grpc.SustainabilitySignalsStub(channel)

# Get carbon intensity for US
request = signals_pb2.LocationRequest(location='US')
response = stub.GetCarbonIntensity(request)

print(f"Carbon Intensity: {response.grams_co2_per_kwh} gCO₂/kWh")
print(f"Source: {response.source}")

# Get thermal data for an HVAC zone
request = signals_pb2.ZoneRequest(zone='datacenter-a-cold-aisle')
response = stub.GetThermalData(request)

print(f"Temperature: {response.temperature_c}°C")
print(f"Humidity: {response.humidity_percent}%")
print(f"Source: {response.source}")
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `PORT` | 50053 | gRPC server port |
| `METRICS_PORT` | 9000 | Prometheus metrics port |
| `ETCD_ENDPOINTS` | etcd.datastore.svc.cluster.local:2379 | etcd connection string |
| `WATTTIME_USERNAME` | - | WattTime username (required) |
| `WATTTIME_PASSWORD` | - | WattTime password (required) |
| `CARBON_CACHE_TTL_SECONDS` | 600 | MOER data cache TTL (10 minutes) |
| `WATTTIME_REGION_CACHE_TTL` | 86400 | Region lookup cache TTL (24 hours) |

## Node Metadata Updates

The Power Management Service now tracks additional node metadata for sustainability:

### New Fields in NodeMetadata

```python
class NodeMetadata(BaseModel):
    node_id: str
    multipass_vm_name: str
    ipmi_address: Optional[str]
    zone: str
    location: str         # Country code (e.g., 'US', 'GB', 'SG')
    hvac_zone: str        # HVAC zone ID (e.g., 'datacenter-a-cold-aisle')
    hardware: HardwareSpecs
```

### Registering a Node with Location and HVAC Zone

```bash
curl -X POST http://localhost:8080/nodes \\
  -H "Content-Type: application/json" \\
  -d '{
    "node_id": "node-001",
    "multipass_vm_name": "k3s-agent1",
    "zone": "us-west-1",
    "location": "US",
    "hvac_zone": "datacenter-a-cold-aisle",
    "hardware": {
      "cpu_cores": 4,
      "memory_gb": 8,
      "disk_gb": 100,
      "power_draw_watts": 200,
      "boot_time_seconds": 30
    }
  }'
```

## WattTime API Details

### Authentication Flow
1. **Login**: `GET /login` with Basic Auth (username + password)
2. **Receive Token**: Valid for 30 minutes
3. **Auto-refresh**: Provider automatically refreshes tokens before expiration

### Data Flow
1. **Region Lookup**: `GET /v3/region-from-loc?latitude=X&longitude=Y` → Returns grid region (e.g., `CAISO_NORTH`)
2. **MOER Fetch**: `GET /v3/forecast?region=CAISO_NORTH` → Returns MOER data in lbs CO2/MWh
3. **Conversion**: lbs/MWh → gCO2/kWh (multiply by 0.453592)

### Free Tier Limitations
- **Full access to CAISO_NORTH region** (California)
- **CO2 percentile data for all regions globally**
- **Rate limits**: Reasonable use for testing and small deployments

## Prometheus Metrics

The service exposes the following metrics on port 9000:

- `sustainability_signals_rpc_requests_total{method}` - Total RPC requests by method
- `sustainability_signals_rpc_latency_seconds{method}` - RPC latency histogram
- `sustainability_signals_rpc_errors_total{method, error_type}` - RPC errors by type

## Troubleshooting

### Service won't start - "Cannot connect to etcd"

Ensure etcd is running and accessible:

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n datastore get pods -l app=etcd
```

### Carbon intensity returns fallback values

Check if WattTime credentials are configured correctly:

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale get secret sustainability-signals-secrets -o yaml
```

View the decoded credentials:

```bash
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale get secret sustainability-signals-secrets \\
  -o jsonpath='{.data.watttime-username}' | base64 -d
echo ""
kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale get secret sustainability-signals-secrets \\
  -o jsonpath='{.data.watttime-password}' | base64 -d
```

### Authentication errors from WattTime API

Verify credentials are valid by testing login manually:

```bash
curl -X GET "https://api.watttime.org/login" \\
  -u "your_username:your_password"
```

### HVAC zones return "fallback-default"

Run the initialization script to populate zones:

```bash
python init_hvac_zones.py --etcd-endpoints localhost:2379
```

## Key Differences from Electricity Maps

| Feature | WattTime | Electricity Maps (Previous) |
|---------|----------|----------------------------|
| **Data Type** | Marginal emissions (MOER) | Average emissions |
| **Location Format** | Grid regions via lat/lon | Country codes (2-letter) |
| **Coverage** | 200+ countries (grid-level) | 190+ countries (country-level) |
| **Authentication** | Username + Password → Token | API key header |
| **Free Tier** | Full access to CAISO_NORTH | Full API with key |
| **Best For** | Real-time load shifting | Carbon accounting/reporting |
| **Units** | lbs CO2/MWh (converted to gCO2/kWh) | gCO2/kWh |

## Files Reference

- `server.py` - gRPC server implementation
- `carbon_provider.py` - WattTime carbon intensity provider
- `thermal_provider.py` - HVAC thermal data provider
- `signals.proto` - Protocol buffer definitions
- `init_hvac_zones.py` - HVAC zone initialization script
- `requirements.txt` - Python dependencies

## Integration Examples

### Decision Engine Integration

```python
# In decision_engine/server.py
def GetOptimalNode(self, request, context):
    # Get MOER data for node location
    moer_data = signals_stub.GetCarbonIntensity(
        pb2_signals.LocationRequest(location=node.metadata.location)
    )

    # Get thermal data for node HVAC zone
    thermal_data = signals_stub.GetThermalData(
        pb2_signals.ZoneRequest(zone=node.metadata.hvac_zone)
    )

    # Use in scoring algorithm (marginal emissions for load shifting)
    sustainability_score = calculate_score(
        marginal_emissions=moer_data.grams_co2_per_kwh,
        temperature=thermal_data.temperature_c,
        energy_consumption=thermal_data.energy_consumption_kwh
    )
```

## Next Steps

1. ✅ Complete implementation with WattTime API
2. 🔄 Integrate with decision_engine for carbon-aware scheduling
3. 🔄 Integrate with consolidation_engine for thermal-aware consolidation
4. 📊 Create Grafana dashboards for sustainability metrics
5. 🧪 Add comprehensive test suite
6. 📍 Add optional lat/lon fields to node metadata for improved accuracy
