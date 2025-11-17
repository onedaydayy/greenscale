#!/bin/bash

# GreenScale Node Registration Script
# Registers k3s cluster nodes in etcd via power_management_service API

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KUBECONFIG_PATH="${SCRIPT_DIR}/../k3s-kubeconfig.yaml"
PMS_URL="${PMS_URL:-http://localhost:8080}"

# Detect if running in WSL
IS_WSL=false
if grep -qi microsoft /proc/version 2>/dev/null; then
  IS_WSL=true
fi

# Function to convert WSL path to Windows path
wsl_to_windows_path() {
  local wsl_path="$1"
  if [[ "$IS_WSL" == "true" ]]; then
    wslpath -w "$wsl_path" 2>/dev/null || echo "$wsl_path"
  else
    echo "$wsl_path"
  fi
}

# Detect kubectl command (use .exe on Windows/WSL)
if command -v kubectl.exe &> /dev/null; then
    KUBECTL_CMD="kubectl.exe"
elif command -v kubectl &> /dev/null; then
    KUBECTL_CMD="kubectl"
else
    KUBECTL_CMD=""
fi

# Function to get kubeconfig path for kubectl (converts to Windows path if using kubectl.exe in WSL)
get_kubeconfig_for_kubectl() {
    if [[ "$KUBECTL_CMD" == "kubectl.exe" ]] && [[ "$IS_WSL" == "true" ]]; then
        wsl_to_windows_path "$KUBECONFIG_PATH"
    else
        echo "$KUBECONFIG_PATH"
    fi
}

echo "=================================================="
echo "GreenScale Node Registration"
echo "=================================================="
echo ""
echo "Power Management Service URL: $PMS_URL"
echo ""

# Check if kubeconfig exists (using WSL path for file check)
if [ ! -f "$KUBECONFIG_PATH" ]; then
    echo "ERROR: kubeconfig not found at $KUBECONFIG_PATH"
    echo "Please run provision-k3s-cluster.sh first"
    exit 1
fi

# Check if kubectl is available
if [ -z "$KUBECTL_CMD" ]; then
    echo "ERROR: kubectl is not installed"
    exit 1
fi

# Check if curl is available
if ! command -v curl &> /dev/null; then
    echo "ERROR: curl is not installed"
    exit 1
fi

# Check if jq is available
if ! command -v jq &> /dev/null; then
    echo "ERROR: jq is not installed"
    echo "Install with: sudo apt install jq (Ubuntu) or brew install jq (macOS)"
    exit 1
fi

echo "Checking power_management_service availability..."
echo ""

# Wait for power_management_service to be available (with timeout)
MAX_RETRIES=30
RETRY_COUNT=0

while [ $RETRY_COUNT -lt $MAX_RETRIES ]; do
    if curl -s -f "${PMS_URL}/health" > /dev/null 2>&1; then
        echo "✓ Power management service is available"
        break
    fi

    RETRY_COUNT=$((RETRY_COUNT + 1))
    echo "Waiting for power management service... (attempt $RETRY_COUNT/$MAX_RETRIES)"
    sleep 2
done

if [ $RETRY_COUNT -eq $MAX_RETRIES ]; then
    echo "ERROR: Power management service is not available at $PMS_URL"
    echo ""
    echo "Make sure it's running:"
    echo "  Option 1 (port-forward): $KUBECTL_CMD --kubeconfig $(get_kubeconfig_for_kubectl) -n greenscale port-forward svc/power-management-service 8080:8000"
    echo "  Option 2 (local dev):    cd pkg/power_management_service && uvicorn main:app --port 8000"
    exit 1
fi

echo ""
echo "Registering k3s nodes in GreenScale..."
echo "------------------------------------------------------"

# Function to register a node
register_node() {
    local node_id=$1
    local multipass_vm_name=$2
    local cpus=$3
    local memory_gb=$4
    local zone=$5
    local location=$6
    local hvac_zone=$7

    echo ""
    echo "Registering node: $node_id"
    echo "  VM:         $multipass_vm_name"
    echo "  Resources:  ${cpus} CPUs, ${memory_gb} GB RAM"
    echo "  Zone:       $zone"
    echo "  Location:   $location"
    echo "  HVAC Zone:  $hvac_zone"

    # Set realistic hardware specifications based on node
    # Using representative CPU models with realistic TDP and power characteristics
    case $node_id in
        "k3s-master")
            cpu_model="Intel Xeon E5-2670 v2"
            cpu_tdp=115
            power_idle=45
            power_max=95
            boot_time=45
            ;;
        "k3s-agent1")
            cpu_model="Intel Pentium G4400"
            cpu_tdp=54
            power_idle=30
            power_max=65
            boot_time=40
            ;;
        "k3s-agent2")
            cpu_model="AMD EPYC 7402P"
            cpu_tdp=180
            power_idle=60
            power_max=150
            boot_time=50
            ;;
        k3s-client-*)
            # Customer VMs use Intel Core i5-9400 (TDP: 65W, Idle: 25W, Max: 60W)
            cpu_model="Intel Core i5-9400"
            cpu_tdp=65
            power_idle=25
            power_max=60
            boot_time=40
            ;;
        *)
            # Default fallback values
            cpu_model="Generic CPU"
            cpu_tdp=$((cpus * 65))
            power_idle=$((40 + cpus * 10))
            power_max=$((60 + cpus * 20))
            boot_time=45
            ;;
    esac

    echo "  CPU Model:  $cpu_model (TDP: ${cpu_tdp}W)"
    echo "  Power:      ${power_idle}W idle, ${power_max}W max"

    # Create JSON payload with enhanced hardware metadata
    payload=$(jq -n \
        --arg node_id "$node_id" \
        --arg multipass_vm "$multipass_vm_name" \
        --arg zone "$zone" \
        --arg location "$location" \
        --arg hvac_zone "$hvac_zone" \
        --arg cpu_model "$cpu_model" \
        --argjson cpus "$cpus" \
        --argjson memory_gb "$memory_gb" \
        --argjson cpu_tdp "$cpu_tdp" \
        --argjson power_idle "$power_idle" \
        --argjson power_max "$power_max" \
        --argjson boot_time "$boot_time" \
        '{
            node_id: $node_id,
            multipass_vm_name: $multipass_vm,
            ipmi_address: "simulated",
            zone: $zone,
            location: $location,
            hvac_zone: $hvac_zone,
            hardware: {
                cpu_cores: $cpus,
                cpu_model: $cpu_model,
                cpu_tdp_watts: $cpu_tdp,
                memory_gb: $memory_gb,
                disk_gb: 20,
                power_draw_idle_watts: $power_idle,
                power_draw_max_watts: $power_max,
                boot_time_seconds: $boot_time
            }
        }')

    # Register node via API
    response=$(curl -s -X POST "${PMS_URL}/nodes" \
        -H "Content-Type: application/json" \
        -d "$payload")

    # Check if registration was successful
    if echo "$response" | jq -e '.node_id' > /dev/null 2>&1; then
        echo "  ✓ Node $node_id registered successfully"

        # Update state to 'running' since VMs are already running
        curl -s -X POST "${PMS_URL}/nodes/${node_id}/power-on" > /dev/null 2>&1 || true
        echo "  ✓ Node state updated to 'running'"
    else
        error_detail=$(echo "$response" | jq -r '.detail // "Unknown error"')
        echo "  ✗ Failed to register $node_id: $error_detail"
        return 1
    fi
}

# Register core nodes in parallel for faster deployment
echo "Registering core nodes (parallel)..."

{
    # Register k3s-master (control plane in cool zone)
    # HVAC Zone: hvac-zone-1 (20°C, cool - optimal for consolidation)
    register_node \
        "k3s-master" \
        "k3s-master" \
        2 \
        2 \
        "zone-a" \
        "US" \
        "hvac-zone-1" &

    # Register k3s-agent1 (low-power worker in medium zone)
    # HVAC Zone: hvac-zone-2 (22°C, medium - normal operation)
    register_node \
        "k3s-agent1" \
        "k3s-agent1" \
        1 \
        1 \
        "zone-b" \
        "US" \
        "hvac-zone-2" &

    # Register k3s-agent2 (high-power worker in hot zone)
    # HVAC Zone: hvac-zone-3 (26°C, hot - should be evacuated during consolidation)
    register_node \
        "k3s-agent2" \
        "k3s-agent2" \
        4 \
        4 \
        "zone-c" \
        "US" \
        "hvac-zone-3" &

    # Wait for all core node registrations to complete
    wait
}

# Auto-detect and register customer VMs (k3s-client-N)
# HVAC Zone: default (22°C, medium temperature - normal operation)
echo ""
echo "Detecting customer VMs (k3s-client-N)..."

# Get list of nodes from k3s cluster
if [ -n "$KUBECTL_CMD" ] && [ -f "$KUBECONFIG_PATH" ]; then
    customer_nodes=$($KUBECTL_CMD --kubeconfig "$(get_kubeconfig_for_kubectl)" get nodes -o name 2>/dev/null | grep "k3s-client-" | sed 's|node/||' || true)

    if [ -n "$customer_nodes" ]; then
        echo "Found customer VMs in k3s cluster:"
        echo "$customer_nodes" | while read -r node_name; do
            echo "  - $node_name"
        done
        echo ""

        # Register each customer node in parallel
        echo "Registering customer nodes (parallel)..."
        pids=()
        while IFS= read -r node_name; do
            if [ -n "$node_name" ]; then
                # Customer VMs all have same specs: 2 CPUs, 2GB RAM
                register_node \
                    "$node_name" \
                    "$node_name" \
                    2 \
                    2 \
                    "customer-zone" \
                    "US" \
                    "default" &
                pids+=($!)
            fi
        done <<< "$customer_nodes"

        # Wait for all customer node registrations to complete
        for pid in "${pids[@]}"; do
            wait $pid
        done
    else
        echo "No customer VMs found (this is normal if using --customer-vms 0)"
    fi
else
    echo "⚠ Unable to query k8s cluster for customer VMs"
    echo "  Skipping automatic customer VM registration"
fi

echo ""
echo "=================================================="
echo "✓ Node registration complete!"
echo "=================================================="
echo ""

# Display registered nodes
echo "Registered nodes:"
nodes_list=$(curl -s "${PMS_URL}/nodes" | jq -r '.[] | "  - \(.node_id): \(.state.power_state) (\(.metadata.hardware.cpu_cores) CPUs, \(.metadata.hardware.memory_gb) GB RAM)"')

if [ -n "$nodes_list" ]; then
    echo "$nodes_list"
else
    echo "  (No nodes returned from API)"
fi

echo ""
echo "Next steps:"
echo "  1. Verify nodes: curl $PMS_URL/nodes | jq"
echo "  2. Deploy GreenScale services: $KUBECTL_CMD --kubeconfig $(get_kubeconfig_for_kubectl) apply -f deploy/k8s/k8s-greenscale.yaml"
echo "  3. Create test workload and watch scheduling decisions"
echo ""
