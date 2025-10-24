# HVAC Zones Initialization

This directory contains the initialization script for populating etcd with HVAC zone configurations used by the GreenScale sustainability signals service.

## Overview

The `init_hvac_zones.py` script creates sample HVAC zones with realistic thermal characteristics in etcd. The sustainability signals service reads these configurations to provide thermal data for scheduling decisions.

## Prerequisites

- GreenScale cluster deployed (etcd running in `datastore` namespace)
- Python 3.11+ installed locally
- `kubectl` configured with k3s-kubeconfig.yaml

## Sample Zones Created

The script initializes 6 zones:

| Zone ID | Base Temp | Humidity | Energy (kWh) | Use Case |
|---------|-----------|----------|--------------|----------|
| datacenter-a-cold-aisle | 18°C | 40% | 8.5 | High-density compute |
| datacenter-a-hot-aisle | 28°C | 35% | 4.2 | Heat exhaust area |
| datacenter-b-zone-1 | 22°C | 45% | 6.0 | Standard compute |
| datacenter-b-zone-2 | 21°C | 42% | 5.8 | Standard compute |
| edge-server-room | 24°C | 48% | 3.5 | Edge/remote site |
| test-lab | 23°C | 50% | 2.0 | Development/testing |

Each zone has realistic variance to simulate dynamic conditions.

## Installation & Execution

### Step 1: Install Dependencies

```bash
cd setup/hvac-zones
pip install -r requirements.txt
```

### Step 2: Port-Forward etcd

In a separate terminal, forward the etcd service port:

```bash
kubectl --kubeconfig ../../k3s-kubeconfig.yaml -n datastore port-forward svc/etcd 2379:2379
```

Keep this terminal open while running the init script.

### Step 3: Run the Initialization Script

In your original terminal:

```bash
python3 init_hvac_zones.py --etcd-endpoints localhost:2379 --verbose
```

### Expected Output

```
[INFO] Connecting to etcd at localhost:2379
[INFO] Successfully connected to etcd at localhost:2379
[INFO] Initializing 6 HVAC zones...
[INFO]   ✓ Created zone: datacenter-a-cold-aisle (18.0°C, 40.0% RH, 8.5 kWh)
[INFO]   ✓ Created zone: datacenter-a-hot-aisle (28.0°C, 35.0% RH, 4.2 kWh)
[INFO]   ✓ Created zone: datacenter-b-zone-1 (22.0°C, 45.0% RH, 6.0 kWh)
[INFO]   ✓ Created zone: datacenter-b-zone-2 (21.0°C, 42.0% RH, 5.8 kWh)
[INFO]   ✓ Created zone: edge-server-room (24.0°C, 48.0% RH, 3.5 kWh)
[INFO]   ✓ Created zone: test-lab (23.0°C, 50.0% RH, 2.0 kWh)
[INFO] Successfully initialized 6/6 zones
[INFO] Verifying HVAC zones...
[INFO] Found 6 HVAC zones in etcd:
[INFO]   ✓ datacenter-a-cold-aisle: 18.5°C, 41.2% RH, 8.7 kWh (source: etcd)
[INFO]   ✓ datacenter-a-hot-aisle: 27.8°C, 36.5% RH, 4.0 kWh (source: etcd)
[INFO]   ✓ datacenter-b-zone-1: 22.3°C, 44.1% RH, 6.2 kWh (source: etcd)
[INFO]   ✓ datacenter-b-zone-2: 21.2°C, 43.0% RH, 5.9 kWh (source: etcd)
[INFO]   ✓ edge-server-room: 24.5°C, 49.2% RH, 3.6 kWh (source: etcd)
[INFO]   ✓ test-lab: 23.1°C, 51.0% RH, 2.1 kWh (source: etcd)
[INFO] ✓ HVAC zone initialization complete!
```

## Command-Line Options

- `--etcd-endpoints <host:port>` - etcd connection string (default: `localhost:2379`)
- `--clear-existing` - Delete all existing HVAC zones before initializing
- `--verbose` - Enable detailed debug logging

## Reinitializing or Clearing Zones

To clear and reinitialize zones:

```bash
python3 init_hvac_zones.py --etcd-endpoints localhost:2379 --clear-existing --verbose
```

## Troubleshooting

### Connection Refused

If you see `Failed to connect to etcd: Connection refused`:
- Ensure the port-forward is running in another terminal
- Check that etcd pod is running: `kubectl --kubeconfig ../../k3s-kubeconfig.yaml -n datastore get pods`

### No Zones Created

If zones aren't being created:
- Check etcd logs: `kubectl --kubeconfig ../../k3s-kubeconfig.yaml -n datastore logs deployment/etcd`
- Try running with `--verbose` flag for detailed error messages

## Verifying Zones in Sustainability Signals Service

After initialization, you can verify the zones are being used:

```bash
# Port-forward the sustainability signals service
kubectl --kubeconfig ../../k3s-kubeconfig.yaml -n greenscale port-forward svc/sustainability-signals 50053:50053

# Query thermal data (requires grpcurl or similar gRPC client)
grpcurl -plaintext -d '{"zone": "datacenter-a-cold-aisle"}' localhost:50053 greenscale.signals.SignalsService/GetThermalData
```

## Integration with GreenScale

The decision engine and consolidation engine query these zones via the sustainability signals service using the `DEFAULT_ZONE` environment variable. Example:

```yaml
env:
  - name: DEFAULT_ZONE
    value: "datacenter-b-zone-1"
```

This allows different schedulers to optimize for different thermal zones in your datacenter.
