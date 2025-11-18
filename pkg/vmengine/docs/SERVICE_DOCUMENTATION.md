# vmEngine - Technical Documentation

## Service Overview

**Service Name**: vmEngine
**Type**: gRPC Server (VM Management)
**Language**: C# .NET 9.0
**gRPC Port**: 5209 (HTTP/2)
**Backend**: Canonical Multipass
**Deployment**: Standalone (runs on host machine, not in Kubernetes)

### Purpose

vmEngine is a **VM lifecycle management service** that provides a programmatic gRPC interface to Canonical Multipass for provisioning, controlling, and monitoring Ubuntu virtual machines used as Kubernetes nodes in the GreenScale cluster.

### Core Responsibilities

1. **VM Provisioning**: Create new Ubuntu VMs with custom CPU, memory, and disk specs
2. **Power Control**: Start and stop VMs (simulates node power management)
3. **VM Deletion**: Remove VMs and purge their data
4. **Status Monitoring**: Query VM state, IP address, and resource allocation
5. **Multipass Abstraction**: Provide clean gRPC API wrapper around Multipass CLI

---

## System Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         vmEngine Service                                │
│                         Port: 5209 (gRPC)                               │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ┌──────────────────────┐        ┌─────────────────────────────┐      │
│  │  VmManagerService    │        │  CliMultipassProvider       │      │
│  │  (gRPC endpoints)    │ ────▶  │  (backend implementation)   │      │
│  │  ▪ ProvisionVm       │        │  ▪ LaunchVmAsync()          │      │
│  │  ▪ StartVm           │        │  ▪ StopVmAsync()            │      │
│  │  ▪ StopVm            │        │  ▪ DeleteVmAsync()          │      │
│  │  ▪ DeleteVm          │        │  ▪ ListVmsAsync()           │      │
│  │  ▪ ListVms           │        │  ▪ GetVmInfoAsync()         │      │
│  │  ▪ GetVmInfo         │        └────────────┬────────────────┘      │
│  └──────────────────────┘                     │                         │
│                                               │ Process.Start()         │
│                                               ▼                         │
│                                  ┌────────────────────────┐            │
│                                  │  Multipass CLI         │            │
│                                  │  (multipass command)   │            │
│                                  │  ▪ launch              │            │
│                                  │  ▪ start/stop          │            │
│                                  │  ▪ delete --purge      │            │
│                                  │  ▪ list --format json  │            │
│                                  │  ▪ info --format json  │            │
│                                  └────────────────────────┘            │
│                                               │                         │
│                                               │ VM management           │
│                                               ▼                         │
│                                  ┌────────────────────────┐            │
│                                  │  Multipass VMs         │            │
│                                  │  ▪ k3s-master          │            │
│                                  │  ▪ k3s-agent1          │            │
│                                  │  ▪ k3s-agent2          │            │
│                                  │  ▪ k3s-client-1        │            │
│                                  │  ▪ k3s-client-2        │            │
│                                  └────────────────────────┘            │
└─────────────────────────────────────────────────────────────────────────┘
```

### Integration in GreenScale

```
┌──────────────────────────┐
│ Power Management Service │ ─── gRPC ──▶ vmEngine (start/stop VMs)
└──────────────────────────┘
           │
           │ Simulates IPMI/BMC power control
           ▼
     Multipass VMs = Kubernetes nodes
```

---

## gRPC API Specifications

### Service Definition (vmmanager.proto)

```protobuf
service VmManager {
  rpc ProvisionVm (ProvisionVmRequest) returns (ProvisionVmResponse);
  rpc DeleteVm (DeleteVmRequest) returns (DeleteVmResponse);
  rpc StartVm (StartVmRequest) returns (StartVmResponse);
  rpc StopVm (StopVmRequest) returns (StopVmResponse);
  rpc ListVms (ListVmsRequest) returns (ListVmsResponse);
  rpc GetVmInfo (GetVmInfoRequest) returns (GetVmInfoResponse);
}
```

### ProvisionVm

**Request**:
```protobuf
message ProvisionVmRequest {
  string name = 1;      // VM name (e.g., "k3s-client-1")
  int32 cpus = 2;       // vCPUs (default: 1)
  string memory = 3;    // Memory (e.g., "2G", default: "1G")
  string disk = 4;      // Disk (e.g., "10G", default: "5G")
  string image = 5;     // Ubuntu version (e.g., "22.04", "jammy")
}
```

**Response**:
```protobuf
message ProvisionVmResponse {
  bool success = 1;     // true if successful
  string vm_id = 2;     // VM name/ID
  string message = 3;   // Success/error message
}
```

**Example**:
```bash
grpcurl -plaintext \
  -d '{
    "name": "k3s-client-1",
    "cpus": 2,
    "memory": "2G",
    "disk": "10G",
    "image": "22.04"
  }' \
  localhost:5209 \
  vmmanager.VmManager/ProvisionVm
```

### StartVm

**Request**:
```protobuf
message StartVmRequest {
  string vm_id = 1;  // VM name to start
}
```

**Response**:
```protobuf
message StartVmResponse {
  bool success = 1;
  string message = 2;
}
```

### StopVm

**Request**:
```protobuf
message StopVmRequest {
  string vm_id = 1;   // VM name to stop
  bool force = 2;     // Force immediate shutdown (default: false)
}
```

**Response**:
```protobuf
message StopVmResponse {
  bool success = 1;
  string message = 2;
}
```

### DeleteVm

**Request**:
```protobuf
message DeleteVmRequest {
  string vm_id = 1;  // VM name to delete
  bool purge = 2;    // Purge immediately (default: true)
}
```

**Response**:
```protobuf
message DeleteVmResponse {
  bool success = 1;
  string message = 2;
}
```

### ListVms

**Request**: Empty

**Response**:
```protobuf
message ListVmsResponse {
  repeated VmInfo vms = 1;
}

message VmInfo {
  string name = 1;      // VM name
  string state = 2;     // "Running", "Stopped", "Suspended"
  string ipv4 = 3;      // IPv4 address (if running)
  string image = 4;     // Ubuntu release
  int32 cpus = 5;       // Number of vCPUs
  string memory = 6;    // Memory allocation
  string disk = 7;      // Disk allocation
}
```

### GetVmInfo

**Request**:
```protobuf
message GetVmInfoRequest {
  string vm_id = 1;  // VM name
}
```

**Response**:
```protobuf
message GetVmInfoResponse {
  bool success = 1;
  VmInfo vm_info = 2;
  string message = 3;  // Error if not successful
}
```

---

## Configuration

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `ASPNETCORE_URLS` | `http://localhost:5209` | HTTP server binding |
| `Logging__LogLevel__Default` | `Information` | Log level |

### appsettings.json

```json
{
  "Logging": {
    "LogLevel": {
      "Default": "Information",
      "Microsoft.AspNetCore": "Warning",
      "vmEngine.Providers": "Debug"
    }
  },
  "Kestrel": {
    "EndPoints": {
      "Http": {
        "Url": "http://localhost:5209"
      },
      "Https": {
        "Url": "https://localhost:5210"
      }
    }
  }
}
```

---

## Multipass CLI Wrapper Implementation

### CliMultipassProvider

The service wraps Multipass CLI commands using C# `Process.Start()`:

**Launch VM**:
```bash
multipass launch \
  --name k3s-client-1 \
  --cpus 2 \
  --memory 2G \
  --disk 10G \
  22.04
```

**Stop VM**:
```bash
multipass stop k3s-client-1  # Graceful shutdown
multipass stop --force k3s-client-1  # Forced shutdown
```

**Start VM**:
```bash
multipass start k3s-client-1
```

**Delete VM**:
```bash
multipass delete --purge k3s-client-1
```

**List VMs**:
```bash
multipass list --format json
```

**Get VM Info**:
```bash
multipass info --format json k3s-client-1
```

---

## Deployment

### Prerequisites

1. **Multipass Installed**:
   ```bash
   sudo snap install multipass
   ```

2. **.NET 9.0 SDK**:
   ```bash
   wget https://dot.net/v1/dotnet-install.sh
   chmod +x dotnet-install.sh
   ./dotnet-install.sh --channel 9.0
   ```

3. **Permissions**:
   ```bash
   sudo usermod -aG multipass $USER
   # Log out and back in
   ```

### Running the Service

**Development**:
```bash
cd pkg/vmengine
dotnet run
```

**Production**:
```bash
# Publish self-contained
dotnet publish -c Release -r linux-x64 --self-contained -o ./publish

# Run published binary
./publish/vmEngine
```

**As Systemd Service**:
```ini
[Unit]
Description=GreenScale vmEngine
After=network.target

[Service]
Type=notify
ExecStart=/opt/greenscale/vmengine/vmEngine
WorkingDirectory=/opt/greenscale/vmengine
User=greenscale
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

---

## Testing

### Automated Test Suite

```bash
cd pkg/vmengine
chmod +x test-grpc-endpoints.sh
./test-grpc-endpoints.sh
```

**Test Sequence**:
1. List existing VMs
2. Provision test VM (`test-vm-12345`)
3. Get VM info
4. Stop VM
5. Start VM
6. Delete VM
7. Verify deletion

### Manual Testing

**Test gRPC Reflection**:
```bash
# List available services
grpcurl -plaintext localhost:5209 list

# List methods
grpcurl -plaintext localhost:5209 list vmmanager.VmManager

# Describe method
grpcurl -plaintext localhost:5209 describe vmmanager.VmManager.ProvisionVm
```

**Test Provisioning**:
```bash
grpcurl -plaintext \
  -d '{"name":"test-vm","cpus":2,"memory":"2G","disk":"10G","image":"22.04"}' \
  localhost:5209 vmmanager.VmManager/ProvisionVm
```

**Test Lifecycle**:
```bash
# Stop VM
grpcurl -plaintext \
  -d '{"vm_id":"test-vm","force":false}' \
  localhost:5209 vmmanager.VmManager/StopVm

# Start VM
grpcurl -plaintext \
  -d '{"vm_id":"test-vm"}' \
  localhost:5209 vmmanager.VmManager/StartVm

# Delete VM
grpcurl -plaintext \
  -d '{"vm_id":"test-vm","purge":true}' \
  localhost:5209 vmmanager.VmManager/DeleteVm
```

---

## Integration with Power Management Service

The Power Management Service uses vmEngine as its backend for VM power control:

**PMS → vmEngine Call Flow**:
```
1. PMS receives POST /nodes/k3s-client-1/power-off
2. PMS makes gRPC call: vmEngine.StopVm(vm_id="k3s-client-1")
3. vmEngine executes: multipass stop k3s-client-1
4. VM stops (simulates physical node power-off)
5. PMS returns success response
```

---

## Troubleshooting

### Service Won't Start

**Error**: Port 5209 already in use

**Diagnosis**:
```bash
sudo lsof -i :5209
```

**Solution**:
```bash
kill -9 <PID>
# Or change port:
export ASPNETCORE_URLS="http://localhost:8080"
dotnet run
```

---

### Multipass Commands Fail

**Error**: "multipass: command not found"

**Solution**:
```bash
# Install Multipass
sudo snap install multipass

# Verify installation
multipass version
```

---

### VM Provisioning Fails

**Error**: "Insufficient resources"

**Diagnosis**:
```bash
free -h  # Check available memory
df -h    # Check disk space
```

**Solution**:
- Reduce VM resources (cpus, memory, disk)
- Delete unused VMs: `multipass delete --purge <vm-name>`
- Free up system resources

---

### gRPC Reflection Not Working

**Error**: "Service not found"

**Solution**:
Ensure reflection is registered in `Program.cs`:
```csharp
builder.Services.AddGrpcReflection();
app.MapGrpcReflectionService();
```

---

## Performance Considerations

- **CLI Overhead**: Each operation spawns a `multipass` process (~100-200ms overhead)
- **Provisioning Time**: ~30-60 seconds to launch a new VM
- **Concurrency**: Service supports concurrent requests
- **Resource Limits**: Check host system resources before mass provisioning

---

## Security

- **No Authentication**: Currently no auth (suitable for trusted internal network only)
- **TLS Support**: Available via HTTPS endpoint (port 5210)
- **Multipass Permissions**: Ensure proper user group membership
- **Production**: Add authentication middleware and bind to specific interfaces

---

## Related Documentation

- **Main README**: `pkg/vmengine/README.md`
- **Testing Guide**: `pkg/vmengine/TESTING.md`
- **Power Management Service**: `pkg/power_management_service/README.md`
- **Multipass Docs**: https://multipass.run/docs
- **gRPC Docs**: https://grpc.io/docs/languages/csharp/
