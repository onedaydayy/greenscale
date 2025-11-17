#!/bin/bash
# GreenScale Docker Image Build and Distribution
#
# PURPOSE:
#   Builds all GreenScale Docker images and loads them into k3s nodes
#   - Builds 7 service images (decision-engine, consolidation-engine, etc.)
#   - Transfers images to all k3s nodes via multipass
#   - Imports images into containerd using ctr
#
# DEPLOYMENT FLOW:
#   Step 1/3: ./setup/provision-k3s-cluster.sh
#   Step 2/3: ./setup/load-images-to-k3s.sh --build --no-cache  <- YOU ARE HERE
#   Step 3/3: ./setup/deploy-greenscale-cluster.sh
#
# USAGE:
#   ./setup/load-images-to-k3s.sh                 # Load pre-built images
#   ./setup/load-images-to-k3s.sh --build         # Build then load
#   ./setup/load-images-to-k3s.sh --no-cache      # Rebuild from scratch
#   ./setup/load-images-to-k3s.sh -b --no-cache   # Same as above
#
# OPTIONS:
#   --build, -b    Build Docker images before loading
#   --no-cache     Build without cache (implies --build)
#   --help, -h     Show help message
#
# PREREQUISITES:
#   - k3s cluster running (provision-k3s-cluster.sh)
#   - docker or docker compose installed
#   - multipass VMs accessible
#
# FEATURES:
#   - Auto-detects WSL environment
#   - Uses Windows multipass.exe in WSL
#   - Converts paths for Windows tools automatically

set -e

# Get the directory where this script is located
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Get the repository root (parent of setup/)
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

# Change to repository root for consistent paths
cd "$REPO_ROOT"

# Parse command line arguments
BUILD_IMAGES=false
NO_CACHE=false

while [[ $# -gt 0 ]]; do
    case $1 in
        --build|-b)
            BUILD_IMAGES=true
            shift
            ;;
        --no-cache)
            NO_CACHE=true
            shift
            ;;
        --help|-h)
            echo "Usage: $0 [options]"
            echo ""
            echo "Options:"
            echo "  --build, -b     Build Docker images before loading (uses docker compose build)"
            echo "  --no-cache      Build without cache (implies --build)"
            echo "  --help, -h      Show this help message"
            echo ""
            echo "Examples:"
            echo "  $0                    # Load pre-built images to k3s cluster"
            echo "  $0 --build            # Build images first, then load to k3s cluster"
            echo "  $0 --build --no-cache # Rebuild images without cache, then load"
            exit 0
            ;;
        *)
            echo "Unknown option: $1"
            echo "Use --help for usage information"
            exit 1
            ;;
    esac
done

# --no-cache implies --build
if [[ "$NO_CACHE" == "true" ]]; then
    BUILD_IMAGES=true
fi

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

# Detect multipass binary
if [[ "$IS_WSL" == "true" ]]; then
  if command -v multipass.exe &> /dev/null; then
    MULTIPASS_BIN="multipass.exe"
  else
    echo "❌ Error: multipass.exe not found in WSL environment"
    echo "   Please install Multipass for Windows: https://multipass.run/"
    exit 1
  fi
else
  if command -v multipass &> /dev/null; then
    MULTIPASS_BIN="multipass"
  else
    echo "❌ Error: multipass not found"
    echo "   Please install Multipass: https://multipass.run/"
    exit 1
  fi
fi

# Detect Docker binary
if command -v docker &> /dev/null; then
  DOCKER_BIN="docker"
elif command -v docker.exe &> /dev/null; then
  DOCKER_BIN="docker.exe"
else
  echo "❌ Error: docker not found"
  echo "   Please install Docker Desktop"
  exit 1
fi

echo "================================================================================"
echo "  Build and Load GreenScale Images to k3s Cluster"
echo "================================================================================"
echo ""
echo "Environment:"
if [[ "$IS_WSL" == "true" ]]; then
  echo "  Platform:  WSL (Windows Subsystem for Linux)"
  echo "  Multipass: $MULTIPASS_BIN (Windows binary)"
else
  echo "  Platform:  Native Linux"
  echo "  Multipass: $MULTIPASS_BIN"
fi
echo "  Docker:    $DOCKER_BIN"
echo ""
echo "Options:"
echo "  Build images:   $BUILD_IMAGES"
if [[ "$BUILD_IMAGES" == "true" ]]; then
  echo "  Build no-cache: $NO_CACHE"
fi
echo ""

# Step 0: Build images if requested
if [[ "$BUILD_IMAGES" == "true" ]]; then
    echo "🔨 Step 0/4: Building Docker images..."
    echo ""

    # Detect docker compose command
    if command -v docker &> /dev/null && docker compose version &> /dev/null 2>&1; then
        COMPOSE_CMD="docker compose"
    elif command -v docker-compose &> /dev/null; then
        COMPOSE_CMD="docker-compose"
    else
        echo "❌ Error: docker compose not found"
        echo "   Please install Docker Compose"
        exit 1
    fi

    echo "   Using: $COMPOSE_CMD"
    echo ""

    # Build core services with docker compose (parallel)
    if [[ "$NO_CACHE" == "true" ]]; then
        echo "   Building core services (no cache, parallel builds)..."
        $COMPOSE_CMD build --no-cache --parallel
    else
        echo "   Building core services (parallel builds)..."
        $COMPOSE_CMD build --parallel
    fi

    echo "   ✅ Core services built"
    echo ""

    # Build standalone services in parallel
    echo "   Building standalone services (parallel builds)..."

    CACHE_FLAG=""
    if [[ "$NO_CACHE" == "true" ]]; then
        CACHE_FLAG="--no-cache"
    fi

    # Launch all builds in parallel
    {
        echo "     Building greenscale-controller..." >&2
        $DOCKER_BIN build $CACHE_FLAG -t greenscale/controller:dev ./cmd/greenscale-controller > /tmp/controller-build.log 2>&1
        echo "     ✅ Controller built" >&2
    } &
    pid_controller=$!

    {
        echo "     Building bms-data-feeder..." >&2
        $DOCKER_BIN build $CACHE_FLAG -t greenscale/bms-data-feeder:dev ./pkg/bms_data_feeder > /tmp/bms-build.log 2>&1
        echo "     ✅ BMS data feeder built" >&2
    } &
    pid_bms=$!

    {
        echo "     Building predictive-scaling-engine..." >&2
        $DOCKER_BIN build $CACHE_FLAG -t greenscale/predictive-scaling-engine:dev ./pkg/predictive_scaling_engine > /tmp/predictive-build.log 2>&1
        echo "     ✅ Predictive scaling engine built" >&2
    } &
    pid_predictive=$!

    # Wait for all builds and check exit codes
    failed=false
    if ! wait $pid_controller; then
        echo "     ❌ Controller build failed! See /tmp/controller-build.log"
        failed=true
    fi
    if ! wait $pid_bms; then
        echo "     ❌ BMS data feeder build failed! See /tmp/bms-build.log"
        failed=true
    fi
    if ! wait $pid_predictive; then
        echo "     ❌ Predictive scaling engine build failed! See /tmp/predictive-build.log"
        failed=true
    fi

    if [[ "$failed" == "true" ]]; then
        echo ""
        echo "❌ One or more standalone builds failed. Check logs above."
        exit 1
    fi

    echo ""
    echo "   ✅ All images built successfully"
    echo ""
else
    echo "⊘ Skipping image build (use --build to enable)"
    echo ""
fi

echo "📦 Step 1/4: Saving Docker images to tar files (parallel)..."

# Save all images in parallel
{
    $DOCKER_BIN save greenscale/decision-engine:dev -o decision-engine.tar &
    $DOCKER_BIN save greenscale/consolidation-engine:dev -o consolidation-engine.tar &
    $DOCKER_BIN save greenscale/sustainability-signals:dev -o sustainability-signals.tar &
    $DOCKER_BIN save greenscale/power-management-service:dev -o power-management-service.tar &
    $DOCKER_BIN save greenscale/power-monitor:dev -o power-monitor.tar &
    $DOCKER_BIN save greenscale/controller:dev -o controller.tar &
    $DOCKER_BIN save greenscale/bms-data-feeder:dev -o bms-data-feeder.tar &
    $DOCKER_BIN save greenscale/predictive-scaling-engine:dev -o predictive-scaling-engine.tar &
    $DOCKER_BIN save greenscale/workload-simulator:dev -o workload-simulator.tar &
    wait
}

echo "   ✅ Images saved successfully"
echo ""

# Dynamically discover all k3s nodes (including customer VMs)
echo "🔍 Discovering k3s cluster nodes..."
if [[ "$IS_WSL" == "true" ]]; then
    # In WSL, use multipass.exe
    all_nodes=$($MULTIPASS_BIN list | grep "k3s-" | awk '{print $1}' || true)
else
    # Native Linux, use multipass
    all_nodes=$($MULTIPASS_BIN list | grep "k3s-" | awk '{print $1}' || true)
fi

# Convert to array
nodes=()
if [ -n "$all_nodes" ]; then
    while IFS= read -r node; do
        nodes+=("$node")
    done <<< "$all_nodes"
fi

# Verify we found nodes
if [ ${#nodes[@]} -eq 0 ]; then
    echo "❌ Error: No k3s nodes found!"
    echo "   Please ensure k3s cluster is provisioned first:"
    echo "   ./setup/provision-k3s-cluster.sh"
    exit 1
fi

echo "   Found ${#nodes[@]} nodes:"
for node in "${nodes[@]}"; do
    echo "   - $node"
done
echo ""

# Array of image tar files
images=("decision-engine.tar" "consolidation-engine.tar" "sustainability-signals.tar" "power-management-service.tar" "power-monitor.tar" "controller.tar" "bms-data-feeder.tar" "predictive-scaling-engine.tar" "workload-simulator.tar")

# Function to process a single node (transfer, import, cleanup)
process_node() {
    local node=$1
    local node_number=$2
    local total_nodes=$3

    echo "[$node_number/$total_nodes] Processing node: $node"

    # Transfer all images to the node
    echo "  📤 Transferring images to $node..."
    for image in "${images[@]}"; do
        # Convert path to Windows format if in WSL
        if [[ "$IS_WSL" == "true" ]]; then
            image_path=$(wsl_to_windows_path "$(pwd)/$image")
            $MULTIPASS_BIN transfer "$image_path" "$node:" 2>/dev/null
        else
            $MULTIPASS_BIN transfer "$image" "$node:" 2>/dev/null
        fi
    done
    echo "  ✅ Transfer complete for $node"

    # Import all images on the node
    echo "  📥 Importing images on $node..."
    for image in "${images[@]}"; do
        $MULTIPASS_BIN exec "$node" -- sudo ctr -n k8s.io images import "$image" 2>/dev/null
    done
    echo "  ✅ Import complete for $node"

    # Clean up tar files on the node
    echo "  🧹 Cleaning up tar files on $node..."
    for image in "${images[@]}"; do
        $MULTIPASS_BIN exec "$node" -- rm -f "$image" 2>/dev/null
    done
    echo "  ✅ Completed processing $node"
}

# Export function and variables for parallel execution
export -f process_node
export -f wsl_to_windows_path
export MULTIPASS_BIN IS_WSL
export -a images

# Step 2: Transfer and import images to all nodes in parallel
echo "📤 Step 2/4: Transferring and importing images to k3s nodes (parallel)..."
echo ""

total_nodes=${#nodes[@]}

# Process all nodes in parallel
pids=()
node_number=0
for node in "${nodes[@]}"; do
    node_number=$((node_number + 1))
    process_node "$node" "$node_number" "$total_nodes" &
    pids+=($!)
done

# Wait for all nodes to complete and track progress
echo ""
echo "Waiting for all nodes to complete processing..."
completed=0
failed=0
for pid in "${pids[@]}"; do
    if wait $pid; then
        completed=$((completed + 1))
    else
        failed=$((failed + 1))
    fi
done

echo ""
if [[ $failed -gt 0 ]]; then
    echo "⚠️  Warning: $failed node(s) failed to process"
    echo "   Completed: $completed/$total_nodes"
    echo "   You may need to manually check and reload images on failed nodes"
else
    echo "✅ All $total_nodes nodes processed successfully"
fi

echo ""
echo "🧹 Step 3/4: Cleaning up local tar files..."
rm -f decision-engine.tar consolidation-engine.tar sustainability-signals.tar power-management-service.tar power-monitor.tar controller.tar bms-data-feeder.tar predictive-scaling-engine.tar workload-simulator.tar
echo "   ✅ Local cleanup complete"

echo ""
echo "✅ Step 4/4: Verifying images on nodes..."
echo ""
for node in "${nodes[@]}"; do
    echo "Images on $node:"
    $MULTIPASS_BIN exec "$node" -- sudo crictl images | grep greenscale || echo "  ⚠️  No greenscale images found on $node"
    echo ""
done

echo "================================================================================"
echo "✅ All images loaded successfully on all nodes!"
echo "================================================================================"
echo ""

# Detect kubectl for instructions
if command -v kubectl.exe &> /dev/null; then
    KUBECTL_INSTR="kubectl.exe"
elif command -v kubectl &> /dev/null; then
    KUBECTL_INSTR="kubectl"
else
    KUBECTL_INSTR="kubectl"
fi

# Get kubeconfig path for instructions
if [[ "$IS_WSL" == "true" ]] && [[ "$KUBECTL_INSTR" == "kubectl.exe" ]]; then
    KUBECONFIG_INSTR=$(wsl_to_windows_path "$(pwd)/k3s-kubeconfig.yaml" 2>/dev/null || echo "k3s-kubeconfig.yaml")
else
    KUBECONFIG_INSTR="k3s-kubeconfig.yaml"
fi

echo "Next steps:"
echo "  1. Restart GreenScale pods to pick up new images:"
echo "     $KUBECTL_INSTR --kubeconfig $KUBECONFIG_INSTR delete pods -n greenscale --all"
echo ""
echo "  2. Check pod status:"
echo "     $KUBECTL_INSTR --kubeconfig $KUBECONFIG_INSTR get pods -n greenscale -w"
echo ""
echo "================================================================================"
