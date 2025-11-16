#!/bin/bash

# Nuclear Option: Delete ALL Multipass VMs via vmEngine
# This script will delete every VM managed by vmEngine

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
echo "WARNING: VM Cleanup (Nuclear Option)"
echo "=================================================="
echo ""
echo "This will delete ALL Multipass VMs managed by vmEngine!"
echo "vmEngine host: $VMENGINE_HOST"
echo ""

# Check if grpcurl is installed
if ! command -v grpcurl &> /dev/null; then
    echo "ERROR: grpcurl is not installed"
    echo "Install with: go install github.com/fullstorydev/grpcurl/cmd/grpcurl@latest"
    exit 1
fi

# Check if jq is installed
if ! command -v jq &> /dev/null; then
    echo "ERROR: jq is not installed"
    echo "Install with: sudo apt install jq (Ubuntu) or brew install jq (macOS)"
    exit 1
fi

# Confirm with user
read -p "Are you sure you want to delete ALL VMs? (yes/no): " confirmation
if [ "$confirmation" != "yes" ]; then
    echo "Aborted"
    exit 0
fi

echo ""
echo "Checking vmEngine service..."

# Check if vmEngine is running
if ! grpcurl -plaintext "$VMENGINE_HOST" list &> /dev/null; then
    echo "ERROR: Cannot connect to vmEngine at $VMENGINE_HOST"
    echo ""
    echo "Falling back to direct multipass commands..."
    echo ""

    # Fallback: Use multipass directly
    if [ -z "$MULTIPASS_CMD" ]; then
        echo "ERROR: multipass is not installed"
        exit 1
    fi

    echo "Listing all VMs..."
    VM_LIST=$($MULTIPASS_CMD list --format csv | tail -n +2 | cut -d',' -f1)

    if [ -z "$VM_LIST" ]; then
        echo "No VMs found"
        exit 0
    fi

    echo "Found VMs:"
    echo "$VM_LIST"
    echo ""

    for vm in $VM_LIST; do
        echo "Deleting VM: $vm"
        $MULTIPASS_CMD delete "$vm" --purge || echo "Failed to delete $vm"
    done

    echo "✓ All VMs deleted via multipass"
    exit 0
fi

echo "✓ vmEngine service is running"
echo ""

# List all VMs via vmEngine
echo "Fetching VM list from vmEngine..."
VM_RESPONSE=$(grpcurl -plaintext -d '{}' "$VMENGINE_HOST" vmmanager.VmManager/ListVms 2>/dev/null)

if [ -z "$VM_RESPONSE" ] || [ "$VM_RESPONSE" == "{}" ]; then
    echo "No VMs found"
    exit 0
fi

# Parse VM names from response
VM_NAMES=$(echo "$VM_RESPONSE" | jq -r '.vms[]?.name // empty')

if [ -z "$VM_NAMES" ]; then
    echo "No VMs found"
    exit 0
fi

echo "Found VMs to delete:"
echo "$VM_NAMES"
echo ""

# Delete each VM
SUCCESS_COUNT=0
FAIL_COUNT=0

while IFS= read -r vm_name; do
    if [ -n "$vm_name" ]; then
        echo "Deleting VM: $vm_name"

        result=$(grpcurl -plaintext \
            -d "{\"vm_id\":\"$vm_name\",\"purge\":true}" \
            "$VMENGINE_HOST" \
            vmmanager.VmManager/DeleteVm 2>&1)

        success=$(echo "$result" | jq -r '.success // false')

        if [ "$success" == "true" ]; then
            echo "  ✓ $vm_name deleted successfully"
            SUCCESS_COUNT=$((SUCCESS_COUNT + 1))
        else
            message=$(echo "$result" | jq -r '.message // "Unknown error"')
            echo "  ✗ Failed to delete $vm_name: $message"
            FAIL_COUNT=$((FAIL_COUNT + 1))
        fi
    fi
done <<< "$VM_NAMES"

echo ""
echo "=================================================="
echo "Cleanup Summary"
echo "=================================================="
echo "Successfully deleted: $SUCCESS_COUNT VMs"
echo "Failed to delete:     $FAIL_COUNT VMs"
echo ""

if [ $FAIL_COUNT -gt 0 ]; then
    echo "Some VMs failed to delete. You may need to manually clean them up:"
    echo "  $MULTIPASS_CMD list"
    echo "  $MULTIPASS_CMD delete <vm-name> --purge"
    exit 1
fi

echo "✓ All VMs deleted successfully"
