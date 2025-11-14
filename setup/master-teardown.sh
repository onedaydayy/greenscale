#!/bin/bash

# GreenScale Master Teardown Script
# Complete cleanup including host processes, Docker images, and all k8s resources

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="${SCRIPT_DIR}/.."
KUBECONFIG_PATH="${PROJECT_ROOT}/k3s-kubeconfig.yaml"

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
echo "GreenScale Master Teardown"
echo "Complete system cleanup"
echo "=================================================="
echo ""

# Color codes for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Parse command line arguments
CLEAN_DOCKER=false
STOP_VMENGINE=false
CLEAN_ETCD_DATA=false

while [[ $# -gt 0 ]]; do
    case $1 in
        --clean-docker)
            CLEAN_DOCKER=true
            shift
            ;;
        --stop-vmengine)
            STOP_VMENGINE=true
            shift
            ;;
        --clean-etcd-data)
            CLEAN_ETCD_DATA=true
            shift
            ;;
        --help)
            echo "Usage: $0 [options]"
            echo ""
            echo "Options:"
            echo "  --clean-docker      Remove built Docker images"
            echo "  --stop-vmengine     Stop vmEngine process after cleanup"
            echo "  --clean-etcd-data   Remove etcd persistent data"
            echo "  --help              Show this help message"
            exit 0
            ;;
        *)
            echo "Unknown option: $1"
            echo "Use --help for usage information"
            exit 1
            ;;
    esac
done

echo "Cleanup options:"
echo "  Stop vmEngine: $STOP_VMENGINE"
echo "  Clean Docker images: $CLEAN_DOCKER"
echo "  Clean etcd data: $CLEAN_ETCD_DATA"
echo ""

# ============================================================================
# Step 1: Delete test workloads in default namespace
# ============================================================================

if [ -f "$KUBECONFIG_PATH" ]; then
    echo "Step 1: Cleaning up test workloads"
    echo "------------------------------------------------------"

    # Check if kubectl is available
    if [ -n "$KUBECTL_CMD" ]; then
        # Delete all pods in default namespace with our test labels/names
        TEST_PODS=$($KUBECTL_CMD --kubeconfig "$(get_kubeconfig_for_kubectl)" get pods -n default -o name 2>/dev/null | grep -E "(auto-power-test|workload-|test-)" || true)

        if [ -n "$TEST_PODS" ]; then
            echo "Deleting test pods:"
            echo "$TEST_PODS" | sed 's/^/  - /'

            $KUBECTL_CMD --kubeconfig "$(get_kubeconfig_for_kubectl)" delete pods -n default \
                -l app=test --ignore-not-found --timeout=30s 2>/dev/null || true

            # Force delete any remaining test pods
            for pod in $TEST_PODS; do
                pod_name=$(echo $pod | cut -d'/' -f2)
                $KUBECTL_CMD --kubeconfig "$(get_kubeconfig_for_kubectl)" delete pod "$pod_name" -n default \
                    --ignore-not-found --force --grace-period=0 2>/dev/null || true
            done

            echo -e "${GREEN}✓${NC} Test workloads deleted"
        else
            echo -e "${YELLOW}○${NC} No test workloads found"
        fi
    else
        echo -e "${YELLOW}⚠${NC} kubectl not found, skipping test workload cleanup"
    fi
    echo ""
fi

# ============================================================================
# Step 2: Run main GreenScale teardown
# ============================================================================

echo "Step 2: Running GreenScale teardown"
echo "------------------------------------------------------"

if [ -f "${SCRIPT_DIR}/teardown-greenscale.sh" ]; then
    bash "${SCRIPT_DIR}/teardown-greenscale.sh"
else
    echo -e "${RED}✗${NC} teardown-greenscale.sh not found!"
    echo "Continuing with remaining cleanup..."
fi
echo ""

# ============================================================================
# Step 3: Clean up Docker images (optional)
# ============================================================================

if [ "$CLEAN_DOCKER" = true ]; then
    echo "Step 3: Cleaning up Docker images"
    echo "------------------------------------------------------"

    if command -v docker &> /dev/null; then
        GREENSCALE_IMAGES=$(docker images --filter=reference='greenscale/*:dev' -q)

        if [ -n "$GREENSCALE_IMAGES" ]; then
            echo "Found GreenScale Docker images:"
            docker images --filter=reference='greenscale/*:dev' --format "table {{.Repository}}\t{{.Tag}}\t{{.Size}}"
            echo ""
            echo "Removing images..."

            docker rmi $GREENSCALE_IMAGES -f || true
            echo -e "${GREEN}✓${NC} Docker images removed"
        else
            echo -e "${YELLOW}○${NC} No GreenScale Docker images found"
        fi

        # Prune dangling images
        echo ""
        echo "Pruning dangling images..."
        docker image prune -f || true
        echo -e "${GREEN}✓${NC} Dangling images pruned"
    else
        echo -e "${YELLOW}⚠${NC} Docker not found, skipping image cleanup"
    fi
    echo ""
else
    echo -e "${YELLOW}⊘ Skipping Docker image cleanup (use --clean-docker to enable)${NC}"
    echo ""
fi

# ============================================================================
# Step 4: Clean up etcd persistent data (optional)
# ============================================================================

if [ "$CLEAN_ETCD_DATA" = true ] && [ -f "$KUBECONFIG_PATH" ]; then
    echo "Step 4: Cleaning etcd persistent data"
    echo "------------------------------------------------------"

    if [ -n "$KUBECTL_CMD" ]; then
        # Delete PVCs in datastore namespace
        ETCD_PVCS=$($KUBECTL_CMD --kubeconfig "$(get_kubeconfig_for_kubectl)" get pvc -n datastore -o name 2>/dev/null || true)

        if [ -n "$ETCD_PVCS" ]; then
            echo "Deleting etcd PVCs:"
            echo "$ETCD_PVCS" | sed 's/^/  - /'

            $KUBECTL_CMD --kubeconfig "$(get_kubeconfig_for_kubectl)" delete pvc --all -n datastore --timeout=30s || true
            echo -e "${GREEN}✓${NC} etcd persistent data removed"
        else
            echo -e "${YELLOW}○${NC} No etcd PVCs found"
        fi
    fi
    echo ""
else
    if [ "$CLEAN_ETCD_DATA" = false ]; then
        echo -e "${YELLOW}⊘ Skipping etcd data cleanup (use --clean-etcd-data to enable)${NC}"
        echo ""
    fi
fi

# ============================================================================
# Step 5: Clean up proto build artifacts
# ============================================================================

echo "Step 5: Cleaning proto build artifacts"
echo "------------------------------------------------------"

PROTO_ARTIFACTS=(
    "${PROJECT_ROOT}/pkg/power_management_service/vmmanager_pb2.py"
    "${PROJECT_ROOT}/pkg/power_management_service/vmmanager_pb2_grpc.py"
    "${PROJECT_ROOT}/pkg/power_management_service/__pycache__"
    "${PROJECT_ROOT}/cmd/greenscale-controller/decision_engine_pb2.py"
    "${PROJECT_ROOT}/cmd/greenscale-controller/decision_engine_pb2_grpc.py"
    "${PROJECT_ROOT}/cmd/greenscale-controller/__pycache__"
)

CLEANED=0
for artifact in "${PROTO_ARTIFACTS[@]}"; do
    if [ -e "$artifact" ]; then
        rm -rf "$artifact"
        echo "  ✓ Removed $(basename $artifact)"
        CLEANED=$((CLEANED + 1))
    fi
done

if [ $CLEANED -gt 0 ]; then
    echo -e "${GREEN}✓${NC} Removed $CLEANED proto artifacts"
else
    echo -e "${YELLOW}○${NC} No proto artifacts found"
fi
echo ""

# ============================================================================
# Step 6: Clean up temporary test files
# ============================================================================

echo "Step 6: Cleaning temporary test files"
echo "------------------------------------------------------"

TEMP_FILES=(
    "/tmp/auto-power-test.yaml"
    "/tmp/greenscale-workloads.yaml"
)

CLEANED=0
for file in "${TEMP_FILES[@]}"; do
    if [ -f "$file" ]; then
        rm -f "$file"
        echo "  ✓ Removed $file"
        CLEANED=$((CLEANED + 1))
    fi
done

if [ $CLEANED -gt 0 ]; then
    echo -e "${GREEN}✓${NC} Removed $CLEANED temporary files"
else
    echo -e "${YELLOW}○${NC} No temporary files found"
fi
echo ""

# ============================================================================
# Step 7: Stop vmEngine process on host
# ============================================================================

if [ "$STOP_VMENGINE" = true ]; then
    echo "Step 7: Stopping vmEngine process"
    echo "------------------------------------------------------"

    VMENGINE_PIDS=$(pgrep -f "dotnet run.*vmengine" || true)

    if [ -n "$VMENGINE_PIDS" ]; then
        echo "Found vmEngine process(es): $VMENGINE_PIDS"
        for pid in $VMENGINE_PIDS; do
            echo "  Killing PID $pid..."
            kill $pid 2>/dev/null || true
            sleep 1

            # Force kill if still running
            if ps -p $pid > /dev/null 2>&1; then
                echo "  Force killing PID $pid..."
                kill -9 $pid 2>/dev/null || true
            fi
        done
        echo -e "${GREEN}✓${NC} vmEngine process stopped"
    else
        echo -e "${YELLOW}○${NC} No vmEngine process found"
    fi

    # Clean up vmEngine log
    if [ -f /tmp/vmengine.log ]; then
        rm -f /tmp/vmengine.log
        echo "✓ Removed vmEngine log"
    fi

    echo ""
else
    echo -e "${YELLOW}⊘ Skipping vmEngine shutdown (use --stop-vmengine to enable)${NC}"
    echo ""
fi

# ============================================================================
# Summary
# ============================================================================

echo "=================================================="
echo -e "${GREEN}✓ Master Teardown Complete!${NC}"
echo "=================================================="
echo ""
echo "Summary of actions:"
echo "  ✓ Test workloads cleaned up"
echo "  ✓ GreenScale services removed"
echo "  ✓ k3s cluster destroyed"
echo "  ✓ Local artifacts cleaned"

if [ "$STOP_VMENGINE" = true ]; then
    echo "  ✓ vmEngine process stopped"
fi

if [ "$CLEAN_DOCKER" = true ]; then
    echo "  ✓ Docker images removed"
fi

if [ "$CLEAN_ETCD_DATA" = true ]; then
    echo "  ✓ etcd persistent data removed"
fi

echo ""
if [ "$STOP_VMENGINE" = true ]; then
    echo "To redeploy GreenScale from scratch:"
    echo "  1. Start vmEngine: cd pkg/vmengine && ASPNETCORE_URLS=\"http://0.0.0.0:5209\" dotnet run"
    echo "  2. Provision cluster: ./setup/provision-k3s-cluster.sh"
    echo "  3. Build and load images: ./load-images-to-k3s.sh --build"
    echo "  4. Deploy everything: ./setup/deploy-greenscale-cluster.sh"
else
    echo "To redeploy GreenScale from scratch:"
    echo "  1. Provision cluster: ./setup/provision-k3s-cluster.sh"
    echo "  2. Build and load images: ./load-images-to-k3s.sh --build"
    echo "  3. Deploy everything: ./setup/deploy-greenscale-cluster.sh"
    echo ""
    echo "Note: vmEngine is still running and ready to use"
fi
echo ""
echo "Or deploy manually:"
if [ -n "$KUBECTL_CMD" ]; then
    echo "  - Deploy etcd: $KUBECTL_CMD --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/etcd-official.yaml"
    echo "  - Deploy services: $KUBECTL_CMD --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/k8s-greenscale.yaml"
else
    echo "  - Deploy etcd: kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/etcd-official.yaml"
    echo "  - Deploy services: kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/k8s-greenscale.yaml"
fi
echo "  - Initialize nodes: ./setup/init-greenscale-nodes.sh (with port-forward active)"
echo ""
