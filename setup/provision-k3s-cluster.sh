#!/bin/bash
# GreenScale K3s Cluster Provisioning via vmEngine
#
# PURPOSE:
#   Provisions heterogeneous Multipass VMs and installs k3s cluster
#   - Creates 3 VMs: k3s-master (2CPU/2GB), k3s-agent1 (1CPU/1GB), k3s-agent2 (4CPU/4GB)
#   - Optionally creates customer VMs: k3s-client-1, k3s-client-2, ..., k3s-client-N (default: 1)
#   - Installs k3s server on master and joins agent nodes
#   - Generates k3s-kubeconfig.yaml for cluster access
#
# DEPLOYMENT FLOW:
#   Step 1/3: ./setup/provision-k3s-cluster.sh [--customer-vms N]
#   Step 2/3: ./setup/load-images-to-k3s.sh --build --no-cache
#   Step 3/3: ./setup/deploy-greenscale-cluster.sh
#
# USAGE:
#   ./setup/provision-k3s-cluster.sh                    # Core cluster + 1 customer VM (default)
#   ./setup/provision-k3s-cluster.sh --customer-vms 2   # Core cluster + 2 customer VMs
#   ./setup/provision-k3s-cluster.sh --customer-vms 0   # Core cluster only (no customer VMs)
#
# ENVIRONMENT:
#   VMENGINE_HOST   - vmEngine gRPC address (default: localhost:5209)
#
# PREREQUISITES:
#   - vmEngine service running (cd pkg/vmengine && dotnet run)
#   - grpcurl, kubectl, multipass installed
#
# OUTPUT:
#   - k3s-kubeconfig.yaml in project root
#   - 3+ Multipass VMs running k3s cluster

set -e

VMENGINE_HOST="${VMENGINE_HOST:-localhost:5209}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
CUSTOMER_VMS=1  # Default: 1 customer VM

# Parse command line arguments
while [[ $# -gt 0 ]]; do
  case $1 in
    --customer-vms)
      CUSTOMER_VMS="$2"
      shift 2
      ;;
    --help|-h)
      echo "Usage: $0 [options]"
      echo ""
      echo "Options:"
      echo "  --customer-vms N    Provision N customer VMs (k3s-client-1, k3s-client-2, ..., k3s-client-N)"
      echo "                      Each VM: 2 CPUs, 2GB RAM, 20GB disk"
      echo "                      Default: 1 customer VM"
      echo "  --help, -h          Show this help message"
      echo ""
      echo "Examples:"
      echo "  $0                    # Core cluster + 1 customer VM (default)"
      echo "  $0 --customer-vms 2   # Core cluster + 2 customer VMs"
      echo "  $0 --customer-vms 0   # Core cluster only (no customer VMs)"
      exit 0
      ;;
    *)
      echo "Unknown option: $1"
      echo "Use --help for usage information"
      exit 1
      ;;
  esac
done

# Detect multipass command (use .exe on Windows/WSL)
if command -v multipass.exe &> /dev/null; then
    MULTIPASS_CMD="multipass.exe"
elif command -v multipass &> /dev/null; then
    MULTIPASS_CMD="multipass"
else
    echo "ERROR: multipass not found"
    exit 1
fi

# Detect kubectl command (use .exe on Windows/WSL)
if command -v kubectl.exe &> /dev/null; then
    KUBECTL_CMD="kubectl.exe"
elif command -v kubectl &> /dev/null; then
    KUBECTL_CMD="kubectl"
else
    echo "ERROR: kubectl not found"
    exit 1
fi

# Detect helm command (use .exe on Windows/WSL)
if command -v helm.exe &> /dev/null; then
    HELM_CMD="helm.exe"
elif command -v helm &> /dev/null; then
    HELM_CMD="helm"
else
    HELM_CMD=""  # Optional, so don't exit if missing
fi

echo "=================================================="
echo "GreenScale K3s Cluster Provisioning"
echo "Using vmEngine at: $VMENGINE_HOST"
echo "=================================================="
echo ""

# Check if grpcurl is installed
if ! command -v grpcurl &> /dev/null; then
    echo "ERROR: grpcurl is not installed"
    echo "Install with: go install github.com/fullstorydev/grpcurl/cmd/grpcurl@latest"
    echo "Or download from: https://github.com/fullstorydev/grpcurl/releases"
    exit 1
fi

# Check if vmEngine is running
echo "Checking vmEngine service..."
if ! grpcurl -plaintext "$VMENGINE_HOST" list &> /dev/null; then
    echo "ERROR: Cannot connect to vmEngine at $VMENGINE_HOST"
    echo "Make sure the service is running:"
    echo "  cd vmengine-service && dotnet run"
    echo "Or via docker-compose:"
    echo "  docker compose up vmengine"
    exit 1
fi
echo "✓ vmEngine service is running"
echo ""

# Function to provision a VM
provision_vm() {
    local name=$1
    local cpus=$2
    local memory=$3
    local disk=$4
    local image=${5:-22.04}

    echo "Provisioning VM: $name (CPUs: $cpus, Memory: $memory, Disk: $disk, Image: $image)"

    result=$(grpcurl -plaintext \
        -d "{\"name\":\"$name\",\"cpus\":$cpus,\"memory\":\"$memory\",\"disk\":\"$disk\",\"image\":\"$image\"}" \
        "$VMENGINE_HOST" \
        vmmanager.VmManager/ProvisionVm)

    success=$(echo "$result" | jq -r '.success')

    if [ "$success" == "true" ]; then
        vm_id=$(echo "$result" | jq -r '.vm_id')
        echo "✓ VM $vm_id provisioned successfully"
        return 0
    else
        message=$(echo "$result" | jq -r '.message')
        echo "✗ Failed to provision $name: $message"
        return 1
    fi
}

# Function to get VM IP
get_vm_ip() {
    local vm_name=$1

    result=$(grpcurl -plaintext \
        -d "{\"vm_id\":\"$vm_name\"}" \
        "$VMENGINE_HOST" \
        vmmanager.VmManager/GetVmInfo)

    echo "$result" | jq -r '.vm_info.ipv4'
}

# Function to wait for VM to be ready
wait_for_vm() {
    local vm_name=$1
    local max_attempts=30
    local attempt=0

    echo "Waiting for $vm_name to be ready..."

    while [ $attempt -lt $max_attempts ]; do
        if $MULTIPASS_CMD exec "$vm_name" -- echo "ready" &> /dev/null; then
            echo "✓ $vm_name is ready"
            return 0
        fi
        attempt=$((attempt + 1))
        sleep 2
    done

    echo "✗ Timeout waiting for $vm_name to be ready"
    return 1
}

echo "=================================================="
echo "Step 1: Provisioning k3s VMs"
echo "=================================================="

# Provision k3s master node
provision_vm "k3s-master" 2 "2G" "20G" "22.04"
sleep 5
wait_for_vm "k3s-master"
echo ""

# Provision k3s agent nodes (heterogeneous for testing)
provision_vm "k3s-agent1" 1 "2G" "20G" "22.04"
sleep 5
wait_for_vm "k3s-agent1"
echo ""

provision_vm "k3s-agent2" 4 "4G" "20G" "22.04"
sleep 5
wait_for_vm "k3s-agent2"
echo ""

echo "=================================================="
echo "Step 2: Installing k3s on master node"
echo "=================================================="

echo "Installing k3s server on k3s-master..."

# Install k3s with error checking and fallback
echo "  Downloading and installing k3s..."

# Try primary installation method
# Use bash with pipefail to catch errors in the pipeline
$MULTIPASS_CMD exec k3s-master -- sudo bash -c "set -o pipefail; curl -fsSL https://get.k3s.io | INSTALL_K3S_EXEC='server --write-kubeconfig-mode=644 --tls-san=k3s-master.mshome.net' sh -"
PRIMARY_RESULT=$?

if [ $PRIMARY_RESULT -eq 0 ]; then
    echo "  ✓ k3s installation completed (primary method)"
else
    echo "  ✗ Primary installation method failed (get.k3s.io may be down)"
    echo "  Trying fallback: GitHub raw install script..."

    # Fallback: Use GitHub raw install script directly
    $MULTIPASS_CMD exec k3s-master -- sudo bash -c "set -o pipefail; curl -fsSL https://raw.githubusercontent.com/k3s-io/k3s/master/install.sh | INSTALL_K3S_EXEC='server --write-kubeconfig-mode=644 --tls-san=k3s-master.mshome.net' sh -"
    FALLBACK_RESULT=$?

    if [ $FALLBACK_RESULT -eq 0 ]; then
        echo "  ✓ k3s installed successfully (GitHub fallback)"
    else
        echo ""
        echo "ERROR: k3s installation failed!"
        echo ""
        echo "Both installation methods failed:"
        echo "  - Primary: get.k3s.io (likely HTTP 500 - server down)"
        echo "  - Fallback: GitHub raw script (also failed)"
        echo ""
        echo "This indicates either:"
        echo "  1. k3s installation servers are experiencing widespread outage"
        echo "  2. VM has no internet connectivity"
        echo "  3. GitHub/k3s infrastructure issues"
        echo ""
        echo "Troubleshooting:"
        echo "  • Check k3s status: curl -I https://get.k3s.io"
        echo "  • Check GitHub: curl -I https://github.com"
        echo "  • Test VM connectivity: multipass exec k3s-master -- ping -c 3 8.8.8.8"
        echo "  • Wait 15-30 minutes and try again (service outages usually resolve quickly)"
        echo ""
        echo "Alternative: You can try manually installing k3s later:"
        echo "  multipass shell k3s-master"
        echo "  curl -sfL https://get.k3s.io | sh -s - server --write-kubeconfig-mode=644"
        echo ""
        exit 1
    fi
fi

# Wait for k3s to be ready with robust polling
echo "Waiting for k3s to initialize..."

MAX_WAIT=120
WAIT_COUNT=0

# Step 1: Wait for k3s systemd service to be active
echo -n "  Waiting for k3s service to start"
while [ $WAIT_COUNT -lt $MAX_WAIT ]; do
    if $MULTIPASS_CMD exec k3s-master -- sudo systemctl is-active k3s &>/dev/null; then
        echo ""
        echo "  ✓ k3s service is active"
        break
    fi
    echo -n "."
    sleep 2
    WAIT_COUNT=$((WAIT_COUNT + 2))
done

if [ $WAIT_COUNT -ge $MAX_WAIT ]; then
    echo ""
    echo "ERROR: k3s service failed to start within $MAX_WAIT seconds"
    echo ""
    echo "Checking k3s service status:"
    $MULTIPASS_CMD exec k3s-master -- sudo systemctl status k3s --no-pager || true
    echo ""
    echo "Recent k3s logs:"
    $MULTIPASS_CMD exec k3s-master -- sudo journalctl -u k3s -n 50 --no-pager || true
    exit 1
fi

# Step 2: Wait for node token file to be created
echo -n "  Waiting for node token file"
WAIT_COUNT=0
while [ $WAIT_COUNT -lt $MAX_WAIT ]; do
    if $MULTIPASS_CMD exec k3s-master -- sudo test -f /var/lib/rancher/k3s/server/node-token 2>/dev/null; then
        echo ""
        echo "  ✓ Node token file created"
        break
    fi
    echo -n "."
    sleep 2
    WAIT_COUNT=$((WAIT_COUNT + 2))
done

if [ $WAIT_COUNT -ge $MAX_WAIT ]; then
    echo ""
    echo "ERROR: Node token file not created within $MAX_WAIT seconds"
    echo ""
    echo "Checking k3s server directory:"
    $MULTIPASS_CMD exec k3s-master -- sudo ls -la /var/lib/rancher/k3s/server/ 2>/dev/null || true
    echo ""
    echo "Checking k3s service status:"
    $MULTIPASS_CMD exec k3s-master -- sudo systemctl status k3s --no-pager || true
    exit 1
fi

echo "✓ k3s server installed and ready"
echo ""

echo "=================================================="
echo "Step 3: Retrieving cluster token and master IP"
echo "=================================================="

TOKEN=$($MULTIPASS_CMD exec k3s-master -- sudo cat /var/lib/rancher/k3s/server/node-token)
MASTER_IP=$(get_vm_ip "k3s-master")

echo "Master IP: $MASTER_IP"
echo "Token: ${TOKEN:0:20}..."
echo ""

echo "=================================================="
echo "Step 4: Joining agent nodes to cluster (parallel)"
echo "=================================================="

# Join agents in parallel with error handling
echo "Joining agent nodes to cluster (with fallback)..."
{
    # Agent 1
    {
        echo "  Joining k3s-agent1 to cluster..."
        if $MULTIPASS_CMD exec k3s-agent1 -- sudo bash -c "set -o pipefail; curl -fsSL https://get.k3s.io | K3S_URL=https://$MASTER_IP:6443 K3S_TOKEN=$TOKEN sh -"; then
            echo "  ✓ k3s-agent1 joined (primary method)"
        elif $MULTIPASS_CMD exec k3s-agent1 -- sudo bash -c "set -o pipefail; curl -fsSL https://raw.githubusercontent.com/k3s-io/k3s/master/install.sh | K3S_URL=https://$MASTER_IP:6443 K3S_TOKEN=$TOKEN sh -"; then
            echo "  ✓ k3s-agent1 joined (GitHub fallback)"
        else
            echo "  ✗ k3s-agent1 join failed"
            exit 1
        fi
    } &
    pid_agent1=$!

    # Agent 2
    {
        echo "  Joining k3s-agent2 to cluster..."
        if $MULTIPASS_CMD exec k3s-agent2 -- sudo bash -c "set -o pipefail; curl -fsSL https://get.k3s.io | K3S_URL=https://$MASTER_IP:6443 K3S_TOKEN=$TOKEN sh -"; then
            echo "  ✓ k3s-agent2 joined (primary method)"
        elif $MULTIPASS_CMD exec k3s-agent2 -- sudo bash -c "set -o pipefail; curl -fsSL https://raw.githubusercontent.com/k3s-io/k3s/master/install.sh | K3S_URL=https://$MASTER_IP:6443 K3S_TOKEN=$TOKEN sh -"; then
            echo "  ✓ k3s-agent2 joined (GitHub fallback)"
        else
            echo "  ✗ k3s-agent2 join failed"
            exit 1
        fi
    } &
    pid_agent2=$!

    # Wait for both joins to complete
    wait $pid_agent1 && wait $pid_agent2
}
AGENT_RESULT=$?

if [ $AGENT_RESULT -ne 0 ]; then
    echo ""
    echo "ERROR: One or more agent nodes failed to join the cluster"
    echo "This is likely due to k3s installation servers being down (Cloudflare outage)"
    exit 1
fi

echo ""

# Provision and join customer VMs if requested
if [ "$CUSTOMER_VMS" -gt 0 ]; then
    echo "=================================================="
    echo "Step 4b: Provisioning and Joining Customer VMs"
    echo "=================================================="
    echo ""
    echo "Provisioning $CUSTOMER_VMS customer VM(s) (sequential due to Multipass)..."
    echo ""

    # Phase 1: Provision all VMs sequentially (Multipass requirement)
    for i in $(seq 1 $CUSTOMER_VMS); do
        VM_NAME="k3s-client-$i"

        echo "[$i/$CUSTOMER_VMS] Provisioning customer VM: $VM_NAME"
        provision_vm "$VM_NAME" 2 "2G" "20G" "22.04"
        sleep 5
        wait_for_vm "$VM_NAME"
        echo ""
    done

    echo "✓ All $CUSTOMER_VMS customer VM(s) provisioned"
    echo ""

    # Phase 2: Join all VMs to cluster in parallel (with fallback)
    echo "Joining customer VMs to cluster (with fallback)..."
    pids=()
    for i in $(seq 1 $CUSTOMER_VMS); do
        VM_NAME="k3s-client-$i"
        {
            echo "  Joining $VM_NAME to cluster..."
            if $MULTIPASS_CMD exec "$VM_NAME" -- sudo bash -c "set -o pipefail; curl -fsSL https://get.k3s.io | K3S_URL=https://$MASTER_IP:6443 K3S_TOKEN=$TOKEN sh -"; then
                echo "  ✓ $VM_NAME joined (primary method)"
            elif $MULTIPASS_CMD exec "$VM_NAME" -- sudo bash -c "set -o pipefail; curl -fsSL https://raw.githubusercontent.com/k3s-io/k3s/master/install.sh | K3S_URL=https://$MASTER_IP:6443 K3S_TOKEN=$TOKEN sh -"; then
                echo "  ✓ $VM_NAME joined (GitHub fallback)"
            else
                echo "  ✗ $VM_NAME join failed"
                exit 1
            fi
        } &
        pids+=($!)
    done

    # Wait for all joins to complete
    JOIN_FAILED=0
    for pid in "${pids[@]}"; do
        wait $pid || JOIN_FAILED=1
    done

    if [ $JOIN_FAILED -eq 1 ]; then
        echo ""
        echo "ERROR: One or more customer VMs failed to join the cluster"
        echo "This is likely due to k3s installation servers being down (Cloudflare outage)"
        exit 1
    fi

    echo ""
    echo "✓ All $CUSTOMER_VMS customer VM(s) joined to cluster"
    echo ""
fi

echo "=================================================="
echo "Step 5: Retrieving kubeconfig"
echo "=================================================="

# Get fresh kubeconfig from the newly created k3s cluster
echo "Retrieving kubeconfig from k3s-master..."
$MULTIPASS_CMD exec k3s-master -- sudo cat /etc/rancher/k3s/k3s.yaml > k3s-kubeconfig.yaml

# Get the master IP for kubeconfig
MASTER_IP=$(get_vm_ip "k3s-master")
echo "Master IP: $MASTER_IP"

# Update server address in kubeconfig
# Note: Using IP instead of hostname because k3s certificate doesn't include hostname by default
# To use hostname, k3s must be installed with --tls-san=k3s-master.mshome.net

# Create a temporary file for sed output to ensure compatibility across platforms
sed "s/127.0.0.1/$MASTER_IP/g" k3s-kubeconfig.yaml > k3s-kubeconfig.yaml.tmp
mv k3s-kubeconfig.yaml.tmp k3s-kubeconfig.yaml

# Verify the kubeconfig was updated correctly
if grep -q "$MASTER_IP" k3s-kubeconfig.yaml; then
    echo "✓ Kubeconfig saved to: $(pwd)/k3s-kubeconfig.yaml"
    echo "✓ Server address: https://$MASTER_IP:6443"
else
    echo "✗ WARNING: Failed to update kubeconfig server address"
    echo "  Manual fix: sed -i 's/127.0.0.1/$MASTER_IP/g' k3s-kubeconfig.yaml"
fi
echo ""

echo "=================================================="
echo "Step 5b: Labeling Nodes"
echo "=================================================="

# Wait for nodes to be ready before labeling
echo "Waiting for all nodes to be ready..."

# Use kubectl wait for robust node readiness check
MAX_WAIT=180
echo -n "  Waiting for nodes to register and become ready"
WAIT_COUNT=0

# Expected nodes: 3 core + customer VMs
EXPECTED_NODES=$((3 + CUSTOMER_VMS))

while [ $WAIT_COUNT -lt $MAX_WAIT ]; do
    # Count how many nodes are Ready
    READY_NODES=$($KUBECTL_CMD --kubeconfig=k3s-kubeconfig.yaml get nodes --no-headers 2>/dev/null | grep -c " Ready " || echo 0)

    if [ "$READY_NODES" -ge "$EXPECTED_NODES" ]; then
        echo ""
        echo "  ✓ All $EXPECTED_NODES nodes are ready"
        break
    fi

    echo -n "."
    sleep 3
    WAIT_COUNT=$((WAIT_COUNT + 3))
done

if [ $WAIT_COUNT -ge $MAX_WAIT ]; then
    echo ""
    echo "WARNING: Not all nodes became ready within $MAX_WAIT seconds"
    echo "Current node status:"
    $KUBECTL_CMD --kubeconfig=k3s-kubeconfig.yaml get nodes || true
    echo ""
    echo "Continuing anyway (nodes may still be initializing)..."
fi

# Label all nodes in parallel
echo "Labeling nodes (parallel)..."

{
    # Label core nodes
    $KUBECTL_CMD --kubeconfig=k3s-kubeconfig.yaml label nodes k3s-master greenscale.io/node-type=core --overwrite 2>/dev/null || true &
    $KUBECTL_CMD --kubeconfig=k3s-kubeconfig.yaml label nodes k3s-agent1 greenscale.io/node-type=core --overwrite 2>/dev/null || true &
    $KUBECTL_CMD --kubeconfig=k3s-kubeconfig.yaml label nodes k3s-agent2 greenscale.io/node-type=core --overwrite 2>/dev/null || true &

    # Label customer nodes (if any)
    if [ "$CUSTOMER_VMS" -gt 0 ]; then
        for i in $(seq 1 $CUSTOMER_VMS); do
            NODE_NAME="k3s-client-$i"
            $KUBECTL_CMD --kubeconfig=k3s-kubeconfig.yaml label nodes "$NODE_NAME" greenscale.io/node-type=customer --overwrite 2>/dev/null || true &
        done
    fi

    # Wait for all labeling operations
    wait
}

echo "✓ Node labeling complete"
echo ""

echo "=================================================="
echo "Step 6: Verifying cluster"
echo "=================================================="

# Final verification - nodes should already be ready from previous step
echo ""
echo "Cluster Nodes:"
$KUBECTL_CMD --kubeconfig=k3s-kubeconfig.yaml get nodes -o wide

echo ""
echo "=================================================="
echo "K3s Cluster Provisioning Complete!"
echo "=================================================="
echo ""
echo "Cluster Summary:"
echo "  - Core nodes: k3s-master, k3s-agent1, k3s-agent2"
if [ "$CUSTOMER_VMS" -gt 0 ]; then
    echo "  - Customer VMs: $CUSTOMER_VMS (k3s-client-1 to k3s-client-$CUSTOMER_VMS)"
else
    echo "  - Customer VMs: None"
fi
echo ""
echo "Next steps:"
echo "=================================================="
echo ""
echo "1. Export KUBECONFIG:"
echo "   export KUBECONFIG=$(pwd)/k3s-kubeconfig.yaml"
echo ""
echo "2. Deploy etcd datastore:"
echo "   $KUBECTL_CMD --kubeconfig=k3s-kubeconfig.yaml apply -f ${PROJECT_ROOT}/deploy/k8s/etcd-official.yaml"
echo ""
echo "3. Deploy GreenScale services:"
echo "   $KUBECTL_CMD --kubeconfig=k3s-kubeconfig.yaml apply -f ${PROJECT_ROOT}/deploy/k8s/k8s-greenscale.yaml"
echo ""
echo "4. Register nodes in GreenScale (IMPORTANT!):"
echo "   # Wait for power_management_service to be ready, then:"
echo "   $KUBECTL_CMD --kubeconfig=k3s-kubeconfig.yaml -n greenscale port-forward svc/power-management-service 8080:8000 &"
echo "   sleep 5"
echo "   ./setup/init-greenscale-nodes.sh"
echo "   # Or run directly if power_management_service is accessible"
echo ""
echo "5. Deploy monitoring stack (optional):"
if [ -n "$HELM_CMD" ]; then
echo "   # First, add the Prometheus Helm repo:"
echo "   $HELM_CMD repo add prometheus-community https://prometheus-community.github.io/helm-charts"
echo "   $HELM_CMD repo update"
echo "   # Then install kube-prometheus-stack:"
echo "   $HELM_CMD install monitoring prometheus-community/kube-prometheus-stack -n monitoring --create-namespace --kubeconfig k3s-kubeconfig.yaml"
else
echo "   helm repo add prometheus-community https://prometheus-community.github.io/helm-charts"
echo "   helm repo update"
echo "   helm install monitoring prometheus-community/kube-prometheus-stack -n monitoring --create-namespace --kubeconfig k3s-kubeconfig.yaml"
fi
echo "   $KUBECTL_CMD --kubeconfig=k3s-kubeconfig.yaml apply -f ${PROJECT_ROOT}/deploy/monitoring/servicemonitors.yaml"
echo ""
echo "To list VMs via vmEngine:"
echo "   grpcurl -plaintext -d '{}' $VMENGINE_HOST vmmanager.VmManager/ListVms"
echo ""
echo "To teardown everything:"
echo "   ./setup/teardown-greenscale.sh"
echo ""
