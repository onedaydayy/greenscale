#!/bin/bash

# GreenScale K3s Cluster Cleanup via vmEngine
# This script uses the vmEngine gRPC service to delete Multipass VMs

set -e

VMENGINE_HOST="${VMENGINE_HOST:-localhost:5209}"

# Detect multipass command (use .exe on Windows/WSL)
if command -v multipass.exe &> /dev/null; then
    MULTIPASS_CMD="multipass.exe"
elif command -v multipass &> /dev/null; then
    MULTIPASS_CMD="multipass"
else
    MULTIPASS_CMD=""
fi

echo "=================================================="
echo "GreenScale K3s Cluster Cleanup"
echo "Using vmEngine at: $VMENGINE_HOST"
echo "=================================================="
echo ""

# Check if grpcurl is installed
if ! command -v grpcurl &> /dev/null; then
    echo "ERROR: grpcurl is not installed"
    exit 1
fi

# Check if vmEngine is running
echo "Checking vmEngine service..."
if ! grpcurl -plaintext "$VMENGINE_HOST" list &> /dev/null; then
    echo "WARNING: Cannot connect to vmEngine at $VMENGINE_HOST"
    echo "Falling back to direct multipass commands..."
    USE_MULTIPASS=true
else
    echo "✓ vmEngine service is running"
    USE_MULTIPASS=false
fi
echo ""

# Function to delete a VM via vmEngine
delete_vm_grpc() {
    local vm_name=$1

    echo "Deleting VM: $vm_name"

    result=$(grpcurl -plaintext \
        -d "{\"vm_id\":\"$vm_name\",\"purge\":true}" \
        "$VMENGINE_HOST" \
        vmmanager.VmManager/DeleteVm 2>&1)

    success=$(echo "$result" | jq -r '.success' 2>/dev/null || echo "false")

    if [ "$success" == "true" ]; then
        echo "✓ VM $vm_name deleted successfully"
        return 0
    else
        echo "✗ Failed to delete $vm_name (may not exist)"
        return 0  # Don't fail on missing VMs
    fi
}

# Function to delete a VM via multipass directly
delete_vm_multipass() {
    local vm_name=$1

    echo "Deleting VM: $vm_name"

    if [ -z "$MULTIPASS_CMD" ]; then
        echo "✗ ERROR: multipass command not found"
        return 1
    fi

    if $MULTIPASS_CMD list | grep -q "$vm_name"; then
        $MULTIPASS_CMD delete "$vm_name" --purge
        echo "✓ VM $vm_name deleted successfully"
    else
        echo "○ VM $vm_name does not exist"
    fi
}

echo "=================================================="
echo "Deleting k3s cluster VMs"
echo "=================================================="

VMS=("k3s-master" "k3s-agent1" "k3s-agent2")

for vm in "${VMS[@]}"; do
    if [ "$USE_MULTIPASS" == "true" ]; then
        delete_vm_multipass "$vm"
    else
        delete_vm_grpc "$vm"
    fi
    echo ""
done

# Clean up kubeconfig
if [ -f "k3s-kubeconfig.yaml" ]; then
    echo "Removing kubeconfig file..."
    rm -f k3s-kubeconfig.yaml
    echo "✓ k3s-kubeconfig.yaml removed"
fi

echo ""
echo "=================================================="
echo "Cleanup Complete!"
echo "=================================================="
echo ""
echo "To verify all VMs are deleted:"
if [ "$USE_MULTIPASS" == "true" ]; then
    echo "  $MULTIPASS_CMD list"
else
    echo "  grpcurl -plaintext -d '{}' $VMENGINE_HOST vmmanager.VmManager/ListVms"
fi
echo ""
