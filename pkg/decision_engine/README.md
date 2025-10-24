# Decision Engine

The Decision Engine is a gRPC service that makes optimal node placement decisions for Kubernetes workloads based on a multi-factor cost function.

## Algorithm Overview

The decision engine uses a weighted cost function to evaluate all candidate nodes and select the optimal one:

```
Cost(N_i) = w_e * E_cost + w_w * W_cost + w_t * T_cost + w_r * R
```

Where:
- **E_cost** (Energy Cost): Static idle power + dynamic power based on CPU/memory utilization
- **W_cost** (Wake-up Penalty): Large penalty if node is powered-off (discourages cold boots)
- **T_cost** (Thermal Penalty): Cost based on HVAC efficiency and zone cooling [MOCKED]
- **R** (Renewable Mismatch): Carbon intensity penalty based on grid composition [MOCKED]

### Energy Cost Calculation

```
E_cost = idle_power + (cpu_fraction * cpu_power_delta) + (mem_fraction * mem_power_delta)
```

- `idle_power`: Node's base power draw (from hardware specs)
- `cpu_fraction`: Workload CPU request / Node total CPU cores
- `mem_fraction`: Workload memory request / Node total memory
- Power deltas are configurable via environment variables

### Decision Flow

1. **Parse workload requirements** from gRPC request (CPU cores, memory GB)
2. **Fetch all registered nodes** from etcd (metadata + state)
3. **Query Prometheus** for current resource utilization (running nodes only)
4. **Calculate available capacity** for each node
5. **Filter nodes** that can accommodate the workload
6. **Calculate cost** for each valid node
7. **Select node with minimum cost**
8. **Return node ID** or error if insufficient capacity

## Architecture

### Components

- **decision_logic.py**: Core cost function implementation
- **node_manager.py**: etcd and Prometheus data fetching
- **server.py**: gRPC service implementation

### Data Sources

- **etcd**: Node metadata (hardware specs, zone) and state (power state, boot count)
  - Path: `/greenscale/nodes/{node_id}/metadata`
  - Path: `/greenscale/nodes/{node_id}/state`
- **Prometheus**: Real-time CPU/memory utilization for running nodes
- **sustainability_signals**: Carbon intensity and thermal data (gRPC)

## Configuration

Environment variables:

### Service Configuration
- `PORT` - gRPC server port (default: 50051)
- `METRICS_PORT` - Prometheus metrics port (default: 9000)
- `ETCD_ENDPOINTS` - etcd connection string (default: `etcd.datastore.svc.cluster.local:2379`)
- `PROMETHEUS_BASE_URL` - Prometheus API URL
- `SUSTAINABILITY_SIGNALS_ADDR` - Sustainability signals gRPC address
- `DEFAULT_LOCATION` - Default location for carbon intensity
- `DEFAULT_ZONE` - Default zone for thermal data

### Cost Function Weights
- `WEIGHT_ENERGY` - Energy cost weight (default: 1.0)
- `WEIGHT_WAKEUP` - Wake-up penalty weight (default: 1.0)
- `WEIGHT_THERMAL` - Thermal cost weight (default: 0.5)
- `WEIGHT_RENEWABLE` - Renewable mismatch weight (default: 0.5)

### Power Estimation
- `CPU_POWER_DELTA_WATTS` - Dynamic CPU power per core (default: 50.0)
- `MEM_POWER_DELTA_WATTS` - Dynamic memory power per GB (default: 20.0)
- `WAKEUP_PENALTY_VALUE` - Cold boot penalty value (default: 1000.0)

## Local Development

### Prerequisites

1. Python virtual environment with dependencies installed
2. Compiled protobuf files

### Setup

```bash
# From project root
cd /home/user/project/CSC3104_Group11

# Activate virtual environment
source .venv/bin/activate

# Install dependencies
pip install -r pkg/decision_engine/requirements.txt

# Generate protobuf files
cd pkg/decision_engine
python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. decision_engine.proto
python -m grpc_tools.protoc -I../sustainability_signals --python_out=. --grpc_python_out=. ../sustainability_signals/signals.proto
```

### Running Locally

```bash
# Start the server (from pkg/decision_engine directory)
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python \
ETCD_ENDPOINTS=localhost:2379 \
python3 server.py
```

The server will start on port 50051 and metrics will be available on port 9000.

**Note**: Without etcd and registered nodes, the service will return "No nodes available" errors, which is expected.

### Testing with grpcurl

```bash
# Test with a sample workload request
grpcurl -plaintext \
  -import-path . \
  -proto decision_engine.proto \
  -d '{"namespace": "default", "pod_name": "test-pod", "resource_requests": {"cpu": "2", "memory": "4Gi"}}' \
  localhost:50051 \
  decisionengine.DecisionEngine/GetOptimalNode
```

Or use the provided test script:

```bash
./test_grpc.sh
```

### Resource Request Formats

CPU:
- Cores: `"1"`, `"2"`, `"4"`
- Millicores: `"500m"`, `"1000m"`, `"2000m"`

Memory:
- Gigabytes: `"4Gi"`, `"8Gi"`, `"16Gi"`
- Megabytes: `"1024Mi"`, `"4096Mi"`

## Deployment

### Kubernetes Deployment

The decision engine is deployed as part of the GreenScale stack:

```bash
kubectl apply -f deploy/k8s/k8s-greenscale.yaml
```

### Testing in Kubernetes

1. **Port-forward the service**:
   ```bash
   kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale port-forward svc/decision-engine 50051:50051
   ```

2. **Register nodes in Power Management Service** (see PMS README)

3. **Test placement decisions**:
   ```bash
   grpcurl -plaintext \
     -import-path . \
     -proto decision_engine.proto \
     -d '{"namespace": "default", "pod_name": "test-pod", "resource_requests": {"cpu": "2", "memory": "4Gi"}}' \
     localhost:50051 \
     decisionengine.DecisionEngine/GetOptimalNode
   ```

Expected response:
```json
{
  "nodeName": "k3s-agent1",
  "reason": "cost-optimal (2 candidates), state=running, zone=zone-a, carbon=123.5gCO2/kWh"
}
```

## Error Handling

The service returns appropriate gRPC status codes:

- **INVALID_ARGUMENT**: Invalid resource request format
- **FAILED_PRECONDITION**: No nodes registered in cluster
- **RESOURCE_EXHAUSTED**: No nodes can accommodate the workload
- **INTERNAL**: etcd connection failure or internal error

## Monitoring

### Prometheus Metrics

Available at `http://localhost:9000/metrics`:

- `decision_engine_rpc_requests_total{method}` - Total RPC requests
- `decision_engine_rpc_errors_total{method}` - Total RPC errors
- `decision_engine_rpc_latency_seconds{method}` - RPC latency histogram
- `decision_engine_last_carbon_g_per_kwh` - Last observed carbon intensity
- `decision_engine_last_zone_temperature_c` - Last observed temperature
- `decision_engine_cluster_cpu_utilization_ratio` - Cluster CPU utilization
- `decision_engine_cluster_memory_utilization_ratio` - Cluster memory utilization

### Example Queries

```promql
# Average decision latency
rate(decision_engine_rpc_latency_seconds_sum[5m]) / rate(decision_engine_rpc_latency_seconds_count[5m])

# Error rate
rate(decision_engine_rpc_errors_total[5m])

# Request rate
rate(decision_engine_rpc_requests_total[5m])
```

## Future Enhancements

### Phase 1 (Current)
- ✅ Energy cost calculation
- ✅ Wake-up penalty
- ✅ etcd integration for node data
- ✅ Prometheus integration for utilization
- 🔄 Thermal cost (mocked)
- 🔄 Renewable penalty (mocked)

### Phase 2 (Planned)
- Real thermal data integration
- Real-time carbon intensity API integration
- Node affinity/anti-affinity rules
- Taint/toleration support
- Historical placement analysis
- Cost optimization over time windows

## Troubleshooting

### "No module named 'etcd3'"
Install dependencies: `pip install -r requirements.txt`

### "ModuleNotFoundError: No module named 'decision_engine_pb2'"
Generate protobuf files (see Setup section above)

### "Descriptors cannot be created directly"
Use the protobuf workaround:
```bash
export PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python
```

### "No nodes available in cluster"
This is expected when:
- Running locally without etcd
- No nodes registered in PMS
- etcd connection is down

Register nodes using the Power Management Service API.

### "Failed to fetch sustainability signals"
This is a warning, not an error. The decision engine will continue without sustainability data when the service is unavailable.

## See Also

- [Power Management Service README](../power_management_service/README.md)
- [Sustainability Signals README](../sustainability_signals/README.md)
- [Main Project Documentation](../../docs/SETUP.md)
