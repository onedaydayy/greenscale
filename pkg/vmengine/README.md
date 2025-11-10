# VM Engine - Multipass gRPC Service

A gRPC-based service for managing Ubuntu virtual machines through Canonical Multipass. This service provides a simple, programmatic interface for provisioning, managing, and monitoring VMs.

## Table of Contents

- [Features](#features)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Quick Start](#quick-start)
- [API Reference](#api-reference)
- [Usage Examples](#usage-examples)
- [Configuration](#configuration)
- [Development](#development)
- [Testing](#testing)
- [Troubleshooting](#troubleshooting)

## Features

- **Provision VMs**: Create new Ubuntu VMs with custom CPU, memory, and disk specifications
- **Lifecycle Management**: Start, stop, and delete VMs
- **VM Information**: List all VMs and get detailed information about specific instances
- **gRPC API**: Modern, efficient protocol with support for multiple programming languages
- **Extensible Architecture**: Pluggable provider system for different Multipass implementations

## Prerequisites

### Required

- **.NET 9.0 SDK** or later
- **Multipass** - Canonical's VM manager
  ```bash
  sudo snap install multipass
  ```
- **grpcurl** (for testing) - CLI tool for interacting with gRPC services
  ```bash
  # Linux
  go install github.com/fullstorydev/grpcurl/cmd/grpcurl@latest

  # Or download from releases
  wget https://github.com/fullstorydev/grpcurl/releases/download/v1.8.9/grpcurl_1.8.9_linux_x86_64.tar.gz
  tar -xvf grpcurl_1.8.9_linux_x86_64.tar.gz
  sudo mv grpcurl /usr/local/bin/
  ```

### Verify Installation

```bash
# Check .NET
dotnet --version

# Check Multipass
multipass version

# Check grpcurl
grpcurl --version
```

## Installation

### 1. Clone or Navigate to Project

```bash
cd /home/lucas/RiderProjects/vmEngine/vmEngine
```

### 2. Restore Dependencies

```bash
dotnet restore
```

### 3. Build the Project

```bash
dotnet build
```

## Quick Start

### Start the Service

```bash
dotnet run
```

The service will start on:
- HTTP: `http://localhost:5209`
- HTTPS: `https://localhost:5210`

### Create Your First VM

```bash
grpcurl -plaintext \
  -d '{
    "name": "my-first-vm",
    "cpus": 2,
    "memory": "2G",
    "disk": "10G",
    "image": "22.04"
  }' \
  localhost:5209 \
  vmmanager.VmManager/ProvisionVm
```

### List Your VMs

```bash
grpcurl -plaintext \
  -d '{}' \
  localhost:5209 \
  vmmanager.VmManager/ListVms
```

### Get VM Details

```bash
grpcurl -plaintext \
  -d '{"vm_id": "my-first-vm"}' \
  localhost:5209 \
  vmmanager.VmManager/GetVmInfo
```

### Delete the VM

```bash
grpcurl -plaintext \
  -d '{"vm_id": "my-first-vm", "purge": true}' \
  localhost:5209 \
  vmmanager.VmManager/DeleteVm
```

## API Reference

### Available Endpoints

The service exposes the following gRPC methods:

| Method | Description | Input | Output |
|--------|-------------|-------|--------|
| `ProvisionVm` | Create a new VM | `ProvisionVmRequest` | `ProvisionVmResponse` |
| `DeleteVm` | Delete and purge a VM | `DeleteVmRequest` | `DeleteVmResponse` |
| `StartVm` | Start a stopped VM | `StartVmRequest` | `StartVmResponse` |
| `StopVm` | Stop a running VM | `StopVmRequest` | `StopVmResponse` |
| `ListVms` | List all VMs | `ListVmsRequest` | `ListVmsResponse` |
| `GetVmInfo` | Get detailed VM information | `GetVmInfoRequest` | `GetVmInfoResponse` |

### Message Definitions

#### ProvisionVmRequest

```protobuf
message ProvisionVmRequest {
  string name = 1;           // VM name (optional, auto-generated if empty)
  int32 cpus = 2;            // Number of vCPUs (default: 1)
  string memory = 3;         // Memory (e.g., "1G", "512M", default: "1G")
  string disk = 4;           // Disk space (e.g., "5G", "10G", default: "5G")
  string image = 5;          // Ubuntu image (e.g., "22.04", "jammy")
}
```

#### ProvisionVmResponse

```protobuf
message ProvisionVmResponse {
  bool success = 1;          // Operation success status
  string vm_id = 2;          // The name/ID of the provisioned VM
  string message = 3;        // Success or error message
}
```

#### VmInfo

```protobuf
message VmInfo {
  string name = 1;           // VM name/ID
  string state = 2;          // VM state (Running, Stopped, Suspended)
  string ipv4 = 3;           // IPv4 address
  string image = 4;          // Ubuntu image/release
  int32 cpus = 5;            // Number of vCPUs
  string memory = 6;         // Memory allocation
  string disk = 7;           // Disk allocation
}
```

## Usage Examples

### Example 1: Provision Multiple VMs

```bash
# Create a web server
grpcurl -plaintext \
  -d '{"name":"web-server","cpus":2,"memory":"4G","disk":"20G","image":"22.04"}' \
  localhost:5209 vmmanager.VmManager/ProvisionVm

# Create a database server
grpcurl -plaintext \
  -d '{"name":"db-server","cpus":4,"memory":"8G","disk":"50G","image":"22.04"}' \
  localhost:5209 vmmanager.VmManager/ProvisionVm

# Create a dev environment
grpcurl -plaintext \
  -d '{"name":"dev-box","cpus":2,"memory":"4G","disk":"30G","image":"24.04"}' \
  localhost:5209 vmmanager.VmManager/ProvisionVm
```

### Example 2: VM Lifecycle Management

```bash
# Stop a VM (graceful shutdown)
grpcurl -plaintext \
  -d '{"vm_id":"web-server","force":false}' \
  localhost:5209 vmmanager.VmManager/StopVm

# Force stop a VM (immediate)
grpcurl -plaintext \
  -d '{"vm_id":"web-server","force":true}' \
  localhost:5209 vmmanager.VmManager/StopVm

# Start the VM again
grpcurl -plaintext \
  -d '{"vm_id":"web-server"}' \
  localhost:5209 vmmanager.VmManager/StartVm
```

### Example 3: Using with Scripts

```bash
#!/bin/bash
# provision-cluster.sh

GRPC_HOST="localhost:5209"

# Function to provision a VM
provision_vm() {
    local name=$1
    local cpus=$2
    local memory=$3
    local disk=$4

    echo "Provisioning $name..."
    grpcurl -plaintext \
        -d "{\"name\":\"$name\",\"cpus\":$cpus,\"memory\":\"$memory\",\"disk\":\"$disk\"}" \
        "$GRPC_HOST" vmmanager.VmManager/ProvisionVm
}

# Provision a cluster
provision_vm "node-1" 2 "2G" "10G"
provision_vm "node-2" 2 "2G" "10G"
provision_vm "node-3" 2 "2G" "10G"

# List all VMs
echo "Current VMs:"
grpcurl -plaintext -d '{}' "$GRPC_HOST" vmmanager.VmManager/ListVms
```

### Example 4: JSON Output Format

For programmatic parsing:

```bash
# Get VM info as JSON
VM_INFO=$(grpcurl -plaintext \
  -d '{"vm_id":"web-server"}' \
  localhost:5209 vmmanager.VmManager/GetVmInfo)

# Parse with jq
echo "$VM_INFO" | jq -r '.vm_info.ipv4'
# Output: 10.136.144.74

echo "$VM_INFO" | jq -r '.vm_info.state'
# Output: Running
```

## Configuration

### Environment Variables

Configure the service using environment variables:

```bash
# Set custom ports
export ASPNETCORE_URLS="http://localhost:8080"

# Set log level
export Logging__LogLevel__Default="Debug"

# Run the service
dotnet run
```

### appsettings.json

Modify `appsettings.json` for persistent configuration:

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
      }
    }
  }
}
```

## Development

### Project Structure

```
vmEngine/
├── Protos/
│   ├── greet.proto              # Sample gRPC service
│   └── vmmanager.proto          # VM management service definition
├── Services/
│   ├── GreeterService.cs        # Sample service implementation
│   └── VmManagerService.cs      # VM management service
├── Providers/
│   ├── IMultipassProvider.cs    # Provider interface
│   └── CliMultipassProvider.cs  # CLI-based implementation
├── Program.cs                    # Service configuration
├── test-grpc-endpoints.sh       # Automated test script
├── TESTING.md                   # Testing documentation
└── README.md                    # This file
```

### Adding Custom Providers

The architecture supports multiple provider implementations. To add a new provider:

1. **Implement `IMultipassProvider`**:

```csharp
public class MyCustomProvider : IMultipassProvider
{
    public async Task<MultipassResult<string>> LaunchVmAsync(...)
    {
        // Your implementation
    }
    // Implement other methods...
}
```

2. **Register in `Program.cs`**:

```csharp
builder.Services.AddSingleton<IMultipassProvider, MyCustomProvider>();
```

3. **No other changes needed** - the service will automatically use your provider!

### Building for Production

```bash
# Publish self-contained
dotnet publish -c Release -r linux-x64 --self-contained

# Publish framework-dependent (smaller)
dotnet publish -c Release
```

## Testing

### Automated Test Suite

Run the complete test suite:

```bash
chmod +x test-grpc-endpoints.sh
./test-grpc-endpoints.sh
```

This will:
1. List existing VMs
2. Provision a test VM
3. Get VM information
4. Stop the VM
5. Start the VM
6. List VMs again
7. Delete the VM
8. Verify deletion

### Manual Testing

See [TESTING.md](./TESTING.md) for detailed testing instructions including:
- Individual endpoint testing
- Performance testing
- Error scenarios

### Verify Service is Running

```bash
# List available services
grpcurl -plaintext localhost:5209 list

# List VM Manager methods
grpcurl -plaintext localhost:5209 list vmmanager.VmManager

# Describe a method
grpcurl -plaintext localhost:5209 describe vmmanager.VmManager.ProvisionVm
```

## Troubleshooting

### Service Won't Start

**Problem**: Port already in use

```bash
# Find process using port 5209
sudo lsof -i :5209

# Kill the process
kill -9 <PID>
```

**Problem**: .NET SDK not found

```bash
# Install .NET 9.0 SDK
wget https://dot.net/v1/dotnet-install.sh
chmod +x dotnet-install.sh
./dotnet-install.sh --channel 9.0
```

### Multipass Issues

**Problem**: Multipass not found

```bash
# Install Multipass
sudo snap install multipass

# Verify installation
multipass version
```

**Problem**: Permission denied

```bash
# Add user to multipass group
sudo usermod -aG multipass $USER

# Log out and back in for changes to take effect
```

### gRPC Connection Issues

**Problem**: Connection refused

```bash
# Check if service is running
ps aux | grep "dotnet run"

# Check service logs
dotnet run --verbosity detailed
```

**Problem**: gRPC reflection not available

Make sure `Grpc.AspNetCore.Server.Reflection` package is installed and registered:

```csharp
// Program.cs
builder.Services.AddGrpcReflection();
app.MapGrpcReflectionService();
```

### VM Provisioning Fails

**Problem**: Image not found

```bash
# List available images
multipass find

# Use a valid image alias
grpcurl -plaintext \
  -d '{"name":"test","image":"jammy"}' \
  localhost:5209 vmmanager.VmManager/ProvisionVm
```

**Problem**: Insufficient resources

```bash
# Check system resources
free -h
df -h

# Provision with smaller resources
grpcurl -plaintext \
  -d '{"name":"test","cpus":1,"memory":"512M","disk":"5G"}' \
  localhost:5209 vmmanager.VmManager/ProvisionVm
```

## Client Libraries

### Using from Other Languages

gRPC supports multiple languages. Here's how to use the service from different clients:

#### Python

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
        disk="10G"
    )
)
print(f"VM ID: {response.vm_id}")
```

#### Go

```go
import (
    "context"
    "google.golang.org/grpc"
    pb "path/to/vmmanager"
)

conn, _ := grpc.Dial("localhost:5209", grpc.WithInsecure())
client := pb.NewVmManagerClient(conn)

response, _ := client.ProvisionVm(context.Background(), &pb.ProvisionVmRequest{
    Name:   "go-vm",
    Cpus:   2,
    Memory: "2G",
    Disk:   "10G",
})
fmt.Printf("VM ID: %s\n", response.VmId)
```

#### Node.js

```javascript
const grpc = require('@grpc/grpc-js');
const protoLoader = require('@grpc/proto-loader');

const packageDefinition = protoLoader.loadSync('vmmanager.proto');
const vmmanager = grpc.loadPackageDefinition(packageDefinition).vmmanager;

const client = new vmmanager.VmManager('localhost:5209',
    grpc.credentials.createInsecure());

client.provisionVm({
    name: 'node-vm',
    cpus: 2,
    memory: '2G',
    disk: '10G'
}, (error, response) => {
    console.log(`VM ID: ${response.vm_id}`);
});
```

## Performance Considerations

- **Provider Choice**: CLI provider has process overhead. For better performance, consider implementing an FFI provider.
- **Concurrency**: Service supports concurrent requests. Multiple VMs can be provisioned in parallel.
- **Resource Limits**: Check system resources before provisioning multiple VMs.

## Security

- **Authentication**: Currently no authentication. Add authentication middleware for production.
- **TLS**: Service supports HTTPS. Configure certificates in production.
- **Network**: Bind to specific interfaces in production environments.

## Contributing

When adding features:
1. Update the proto definitions in `Protos/vmmanager.proto`
2. Rebuild to regenerate gRPC code
3. Implement provider interface methods
4. Update tests in `test-grpc-endpoints.sh`
5. Update this README

## License

See project license file.

## Support

For issues or questions:
1. Check [TESTING.md](./TESTING.md) for testing guidance
2. Review troubleshooting section above
3. Check Multipass documentation: https://multipass.run/docs

## Related Links

- [Multipass Documentation](https://multipass.run/docs)
- [gRPC Documentation](https://grpc.io/docs/)
- [Protocol Buffers](https://developers.google.com/protocol-buffers)
- [grpcurl GitHub](https://github.com/fullstorydev/grpcurl)
