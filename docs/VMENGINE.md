# vmEngine Integration

GreenScale now includes **vmEngine**, a gRPC-based service for programmatically managing Multipass VMs. This replaces manual `multipass` CLI commands with API calls, enabling automation and integration with other tools.

## Overview

**vmEngine** provides:
- **Programmatic VM Management**: Create, start, stop, and delete VMs via gRPC API
- **Automation**: Automated cluster provisioning and cleanup scripts
- **Multi-language Support**: Access from any language with gRPC support (Go, Python, Node.js, etc.)
- **Observability**: Built-in logging and health checks

## Architecture

```
┌─────────────────────────────────────────┐
│     GreenScale Setup Scripts            │
│  (provision-k3s-cluster.sh)             │
└────────────────┬────────────────────────┘
                 │
                 │ gRPC (HTTP/2)
                 │
┌────────────────▼────────────────────────┐
│          vmEngine Service                │
│       (gRPC Server: :5209)               │
│                                          │
│  Endpoints:                              │
│  - ProvisionVm                           │
│  - DeleteVm                              │
│  - StartVm / StopVm                      │
│  - ListVms / GetVmInfo                   │
└────────────────┬────────────────────────┘
                 │
                 │ CLI Commands
                 │
┌────────────────▼────────────────────────┐
│      Canonical Multipass                 │
│    (VM Hypervisor Manager)               │
└──────────────────────────────────────────┘
```

## Quick Start

### Option 1: Automated Provisioning (Recommended)

Use the provided script to automatically provision the entire k3s cluster:

```bash
# Start vmEngine service
cd vmengine-service
dotnet run &

# Wait for service to start
sleep 3

# Run automated provisioning
cd ../setup
./provision-k3s-cluster.sh
```

This will:
1. Provision 3 VMs (k3s-master, k3s-agent1, k3s-agent2)
2. Install k3s on the master node
3. Join agent nodes to the cluster
4. Generate kubeconfig file

### Option 2: Manual API Calls

Start the service and make individual API calls:

```bash
# Start vmEngine
cd vmengine-service
dotnet run

# In another terminal, provision a VM
grpcurl -plaintext \
  -d '{"name":"my-vm","cpus":2,"memory":"2G","disk":"10G","image":"22.04"}' \
  localhost:5209 \
  vmmanager.VmManager/ProvisionVm

# List all VMs
grpcurl -plaintext \
  -d '{}' \
  localhost:5209 \
  vmmanager.VmManager/ListVms

# Get VM details
grpcurl -plaintext \
  -d '{"vm_id":"my-vm"}' \
  localhost:5209 \
  vmmanager.VmManager/GetVmInfo

# Delete a VM
grpcurl -plaintext \
  -d '{"vm_id":"my-vm","purge":true}' \
  localhost:5209 \
  vmmanager.VmManager/DeleteVm
```

## Running vmEngine

### Standalone Mode

```bash
cd vmengine-service
dotnet run --urls "http://localhost:5209"
```

### Docker Compose Mode

```bash
# From project root
docker compose up vmengine

# Or start all services including vmEngine
docker compose up
```

**Note**: When running in Docker, vmEngine needs access to the host's Multipass. See [Docker Considerations](#docker-considerations) below.

### Production Mode

```bash
cd vmengine-service
dotnet publish -c Release -o ./publish
cd publish
dotnet vmEngine.dll
```

## Setup Scripts

### provision-k3s-cluster.sh

Automatically provisions a 3-node k3s cluster using vmEngine.

**Usage:**
```bash
cd setup
./provision-k3s-cluster.sh
```

**Customization:**
```bash
# Use different vmEngine host
VMENGINE_HOST=remote-host:5209 ./provision-k3s-cluster.sh
```

**What it does:**
1. Checks vmEngine availability
2. Provisions VMs with heterogeneous specs:
   - k3s-master: 2 CPUs, 2G RAM, 20G disk
   - k3s-agent1: 1 CPU, 1G RAM, 20G disk
   - k3s-agent2: 4 CPUs, 4G RAM, 20G disk
3. Installs k3s on master
4. Joins agents to cluster
5. Generates kubeconfig

### cleanup-k3s-cluster.sh

Cleans up all k3s cluster VMs.

**Usage:**
```bash
cd setup
./cleanup-k3s-cluster.sh
```

**Features:**
- Deletes all k3s VMs via vmEngine
- Fallback to direct multipass commands if vmEngine unavailable
- Removes generated kubeconfig file

## API Reference

### ProvisionVm

Create a new VM with custom specifications.

**Request:**
```json
{
  "name": "my-vm",
  "cpus": 2,
  "memory": "2G",
  "disk": "10G",
  "image": "22.04"
}
```

**Response:**
```json
{
  "success": true,
  "vm_id": "my-vm",
  "message": "VM provisioned successfully: my-vm"
}
```

### ListVms

List all managed VMs.

**Request:**
```json
{}
```

**Response:**
```json
{
  "vms": [
    {
      "name": "k3s-master",
      "state": "Running",
      "ipv4": "10.136.144.10",
      "image": "Ubuntu 22.04 LTS",
      "cpus": 2,
      "memory": "2G",
      "disk": "20G"
    }
  ]
}
```

### GetVmInfo

Get detailed information about a specific VM.

**Request:**
```json
{
  "vm_id": "k3s-master"
}
```

**Response:**
```json
{
  "success": true,
  "vm_info": {
    "name": "k3s-master",
    "state": "Running",
    "ipv4": "10.136.144.10",
    "image": "Ubuntu 22.04.5 LTS",
    "cpus": 2,
    "memory": "1.9G",
    "disk": "19.2G"
  },
  "message": "VM information retrieved successfully"
}
```

### StartVm / StopVm

Control VM lifecycle.

**Start:**
```bash
grpcurl -plaintext \
  -d '{"vm_id":"k3s-agent1"}' \
  localhost:5209 \
  vmmanager.VmManager/StartVm
```

**Stop (graceful):**
```bash
grpcurl -plaintext \
  -d '{"vm_id":"k3s-agent1","force":false}' \
  localhost:5209 \
  vmmanager.VmManager/StopVm
```

**Stop (forced):**
```bash
grpcurl -plaintext \
  -d '{"vm_id":"k3s-agent1","force":true}' \
  localhost:5209 \
  vmmanager.VmManager/StopVm
```

### DeleteVm

Delete and optionally purge a VM.

**Request:**
```json
{
  "vm_id": "my-vm",
  "purge": true
}
```

**Response:**
```json
{
  "success": true,
  "message": "VM my-vm deleted successfully"
}
```

## Integration Examples

### Python Client

```python
import grpc
import vmmanager_pb2
import vmmanager_pb2_grpc

channel = grpc.insecure_channel('localhost:5209')
stub = vmmanager_pb2_grpc.VmManagerStub(channel)

# Provision a VM
response = stub.ProvisionVm(
    vmmanager_pb2.ProvisionVmRequest(
        name="python-vm",
        cpus=2,
        memory="2G",
        disk="10G",
        image="22.04"
    )
)

print(f"VM ID: {response.vm_id}, Success: {response.success}")
```

### Go Client

```go
import (
    "context"
    "google.golang.org/grpc"
    pb "path/to/vmmanager"
)

conn, _ := grpc.Dial("localhost:5209", grpc.WithInsecure())
defer conn.Close()

client := pb.NewVmManagerClient(conn)

response, _ := client.ProvisionVm(context.Background(), &pb.ProvisionVmRequest{
    Name:   "go-vm",
    Cpus:   2,
    Memory: "2G",
    Disk:   "10G",
    Image:  "22.04",
})

fmt.Printf("VM ID: %s\n", response.VmId)
```

### Shell Script

```bash
#!/bin/bash

VMENGINE_HOST="localhost:5209"

# Function to provision VM
provision_vm() {
    grpcurl -plaintext \
        -d "{\"name\":\"$1\",\"cpus\":$2,\"memory\":\"$3\",\"disk\":\"$4\"}" \
        "$VMENGINE_HOST" \
        vmmanager.VmManager/ProvisionVm
}

# Provision multiple VMs
provision_vm "web-1" 2 "2G" "10G"
provision_vm "web-2" 2 "2G" "10G"
provision_vm "db-1" 4 "8G" "50G"
```

## Docker Considerations

When running vmEngine in Docker, special considerations are needed for Multipass access:

### Linux (Snap-based Multipass)

The docker-compose.yml includes a volume mount for the Multipass socket:

```yaml
volumes:
  - /var/snap/multipass/common/multipass_socket:/var/snap/multipass/common/multipass_socket
```

You may also need:
```yaml
privileged: true
```

### Windows/macOS

Multipass runs differently on these platforms. Options:

1. **Run vmEngine on Host**: Keep vmEngine running directly on the host instead of in Docker
2. **Network Mode Host**: Use `network_mode: host` in docker-compose
3. **Remote Access**: Configure Multipass for remote access

**Recommended for Windows/macOS:**
```bash
# Run vmEngine directly on host
cd vmengine-service
dotnet run
```

## Troubleshooting

### vmEngine Cannot Connect to Multipass

**Symptom**: API calls fail with "multipass command not found"

**Solutions:**
- Ensure Multipass is installed: `multipass version`
- If in Docker, check volume mounts and permissions
- On Windows/macOS, run vmEngine on host instead of Docker

### Port Already in Use

**Symptom**: Cannot start vmEngine on port 5209

**Solution:**
```bash
# Find process using port
lsof -i :5209

# Kill process or use different port
VMENGINE_HOST=localhost:5210 dotnet run --urls "http://localhost:5210"
```

### VMs Not Appearing in List

**Symptom**: `ListVms` returns empty when VMs exist

**Solution:**
- Check Multipass directly: `multipass list`
- Verify vmEngine has permissions to access multipass
- Check vmEngine logs for errors

## Comparison: Manual vs vmEngine

| Task | Manual Commands | vmEngine API |
|------|----------------|--------------|
| Provision VM | `multipass launch 22.04 -n vm1 -c 2 -m 2G -d 10G` | `grpcurl -d '{"name":"vm1","cpus":2,"memory":"2G","disk":"10G"}' ... /ProvisionVm` |
| List VMs | `multipass list` | `grpcurl -d '{}' ... /ListVms` |
| Delete VM | `multipass delete vm1 --purge` | `grpcurl -d '{"vm_id":"vm1","purge":true}' ... /DeleteVm` |
| Automation | Shell scripts with multipass CLI | Any language with gRPC support |
| Error Handling | Parse text output | Structured JSON responses |
| Observability | Manual logging | Built-in metrics and logging |

## Benefits of vmEngine Integration

1. **Automation**: Scriptable VM management for CI/CD pipelines
2. **Multi-language Support**: Use from Go, Python, Node.js, etc.
3. **Type Safety**: Protocol Buffers provide strong typing
4. **Consistency**: Standardized API across environments
5. **Observability**: Built-in logging and health checks
6. **Future-Proof**: Extensible architecture (CLI, FFI, SDK providers)

## Advanced Usage

### Custom VM Configurations

Create a configuration file for complex setups:

```bash
# vms-config.json
{
  "vms": [
    {"name": "master", "cpus": 2, "memory": "4G", "disk": "20G"},
    {"name": "worker1", "cpus": 4, "memory": "8G", "disk": "50G"},
    {"name": "worker2", "cpus": 4, "memory": "8G", "disk": "50G"}
  ]
}
```

```bash
# provision-from-config.sh
cat vms-config.json | jq -r '.vms[] | @json' | while read vm; do
    grpcurl -plaintext -d "$vm" localhost:5209 vmmanager.VmManager/ProvisionVm
done
```

### Health Monitoring

```bash
# Check vmEngine health
curl http://localhost:5209/

# Monitor logs
docker compose logs -f vmengine
```

### Batch Operations

```bash
# Delete all VMs matching pattern
grpcurl -plaintext -d '{}' localhost:5209 vmmanager.VmManager/ListVms | \
  jq -r '.vms[].name | select(startswith("test-"))' | \
  while read vm; do
    grpcurl -plaintext -d "{\"vm_id\":\"$vm\",\"purge\":true}" localhost:5209 vmmanager.VmManager/DeleteVm
  done
```

## See Also

- [vmEngine README](../vmengine-service/README.md) - Detailed vmEngine documentation
- [SETUP.md](SETUP.md) - General GreenScale setup guide
- [Multipass Documentation](https://multipass.run/docs) - Multipass reference
- [gRPC Documentation](https://grpc.io/docs/) - gRPC guides and tutorials
