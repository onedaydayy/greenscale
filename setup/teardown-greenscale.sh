#!/bin/bash

# GreenScale Complete Teardown Script
# This script removes all GreenScale resources in the correct order

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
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

# Detect helm command (use .exe on Windows/WSL)
if command -v helm.exe &> /dev/null; then
    HELM_CMD="helm.exe"
elif command -v helm &> /dev/null; then
    HELM_CMD="helm"
else
    HELM_CMD=""
fi

# Function to get kubeconfig path for kubectl (converts to Windows path if using kubectl.exe in WSL)
get_kubeconfig_for_kubectl() {
    if [[ "$KUBECTL_CMD" == "kubectl.exe" ]] && [[ "$IS_WSL" == "true" ]]; then
        wsl_to_windows_path "$KUBECONFIG_PATH"
    else
        echo "$KUBECONFIG_PATH"
    fi
}

# Function to convert path for kubectl.exe (if in WSL)
get_path_for_kubectl() {
    local path="$1"
    if [[ "$KUBECTL_CMD" == "kubectl.exe" ]] && [[ "$IS_WSL" == "true" ]]; then
        wsl_to_windows_path "$path"
    else
        echo "$path"
    fi
}

echo "=================================================="
echo "GreenScale Complete Teardown"
echo "=================================================="
echo ""

# Check if kubectl is available
if [ -z "$KUBECTL_CMD" ]; then
    echo "WARNING: kubectl not found"
    echo "Skipping Kubernetes resource cleanup"
    echo ""
# Check if kubeconfig exists
elif [ ! -f "$KUBECONFIG_PATH" ]; then
    echo "WARNING: kubeconfig not found at $KUBECONFIG_PATH"
    echo "Skipping Kubernetes resource cleanup"
    echo ""
else
    echo "Step 1: Deleting GreenScale workloads from Kubernetes"
    echo "------------------------------------------------------"

    if $KUBECTL_CMD --kubeconfig "$(get_kubeconfig_for_kubectl)" get namespace greenscale &> /dev/null; then
        # Try to delete using manifest file if it exists, otherwise delete namespace
        GREENSCALE_MANIFEST="${PROJECT_ROOT}/deploy/k8s/k8s-greenscale.yaml"
        if [ -f "$GREENSCALE_MANIFEST" ]; then
            $KUBECTL_CMD --kubeconfig "$(get_kubeconfig_for_kubectl)" delete -f "$(get_path_for_kubectl "$GREENSCALE_MANIFEST")" --ignore-not-found --timeout=60s 2>/dev/null || true
        else
            # Delete all resources in greenscale namespace
            $KUBECTL_CMD --kubeconfig "$(get_kubeconfig_for_kubectl)" delete all --all -n greenscale --timeout=60s 2>/dev/null || true
        fi
        echo "✓ GreenScale services deleted"
    else
        echo "⊘ GreenScale namespace not found, skipping"
    fi
    echo ""

    echo "Step 2: Deleting monitoring stack"
    echo "------------------------------------------------------"

    if $KUBECTL_CMD --kubeconfig "$(get_kubeconfig_for_kubectl)" get namespace monitoring &> /dev/null; then
        # Try to delete ServiceMonitors if manifest exists
        SERVICEMONITORS_MANIFEST="${PROJECT_ROOT}/deploy/monitoring/servicemonitors.yaml"
        if [ -f "$SERVICEMONITORS_MANIFEST" ]; then
            $KUBECTL_CMD --kubeconfig "$(get_kubeconfig_for_kubectl)" delete -f "$(get_path_for_kubectl "$SERVICEMONITORS_MANIFEST")" --ignore-not-found --timeout=30s 2>/dev/null || true
        fi

        # Delete dashboard ConfigMap
        $KUBECTL_CMD --kubeconfig "$(get_kubeconfig_for_kubectl)" delete configmap greenscale-dashboard -n monitoring --ignore-not-found 2>/dev/null || true

        # Try to uninstall Helm chart if it exists
        if [ -n "$HELM_CMD" ]; then
            $HELM_CMD --kubeconfig "$(get_kubeconfig_for_kubectl)" uninstall monitoring -n monitoring --timeout=60s 2>/dev/null || true
        fi

        # Force delete monitoring namespace if it still exists
        $KUBECTL_CMD --kubeconfig "$(get_kubeconfig_for_kubectl)" delete namespace monitoring --timeout=60s --ignore-not-found 2>/dev/null || true
        echo "✓ Monitoring stack deleted"
    else
        echo "⊘ Monitoring namespace not found, skipping"
    fi
    echo ""

    echo "Step 3: Deleting etcd datastore"
    echo "------------------------------------------------------"

    if $KUBECTL_CMD --kubeconfig "$(get_kubeconfig_for_kubectl)" get namespace datastore &> /dev/null; then
        # Try to delete using manifest file if it exists, otherwise delete namespace
        ETCD_MANIFEST="${PROJECT_ROOT}/deploy/k8s/etcd-official.yaml"
        if [ -f "$ETCD_MANIFEST" ]; then
            $KUBECTL_CMD --kubeconfig "$(get_kubeconfig_for_kubectl)" delete -f "$(get_path_for_kubectl "$ETCD_MANIFEST")" --ignore-not-found --timeout=60s 2>/dev/null || true
        else
            # Delete all resources in datastore namespace
            $KUBECTL_CMD --kubeconfig "$(get_kubeconfig_for_kubectl)" delete all --all -n datastore --timeout=60s 2>/dev/null || true
        fi
        echo "✓ etcd datastore deleted"
    else
        echo "⊘ Datastore namespace not found, skipping"
    fi
    echo ""

    echo "Step 4: Deleting namespaces"
    echo "------------------------------------------------------"

    $KUBECTL_CMD --kubeconfig "$(get_kubeconfig_for_kubectl)" delete namespace greenscale --timeout=60s --ignore-not-found || true
    $KUBECTL_CMD --kubeconfig "$(get_kubeconfig_for_kubectl)" delete namespace datastore --timeout=60s --ignore-not-found || true
    $KUBECTL_CMD --kubeconfig "$(get_kubeconfig_for_kubectl)" delete namespace monitoring --timeout=60s --ignore-not-found || true

    echo "✓ Namespaces deleted"
    echo ""
fi

echo "Step 5: Destroying k3s cluster VMs"
echo "------------------------------------------------------"

if [ -f "${SCRIPT_DIR}/cleanup-k3s-cluster.sh" ]; then
    bash "${SCRIPT_DIR}/cleanup-k3s-cluster.sh"
else
    echo "WARNING: cleanup-k3s-cluster.sh not found"
    echo "Please manually delete VMs if needed"
fi
echo ""

echo "Step 6: Cleaning up local artifacts"
echo "------------------------------------------------------"

# Remove kubeconfig
if [ -f "$KUBECONFIG_PATH" ]; then
    rm -f "$KUBECONFIG_PATH"
    echo "✓ Removed k3s-kubeconfig.yaml"
fi

# Remove any GreenScale-related kubectl configs
rm -rf ~/.kube/greenscale-* 2>/dev/null || true

# Remove generated proto files from power_management_service
PROTO_FILES=(
    "${PROJECT_ROOT}/pkg/power_management_service/vmmanager_pb2.py"
    "${PROJECT_ROOT}/pkg/power_management_service/vmmanager_pb2_grpc.py"
    "${PROJECT_ROOT}/pkg/power_management_service/__pycache__"
)

for file in "${PROTO_FILES[@]}"; do
    if [ -e "$file" ]; then
        rm -rf "$file"
        echo "✓ Removed $(basename $file)"
    fi
done

echo "✓ Local artifacts cleaned up"
echo ""

echo "=================================================="
echo "✓ GreenScale teardown complete!"
echo "=================================================="
echo ""
echo "Summary:"
echo "  - Kubernetes workloads deleted"
echo "  - Monitoring stack removed"
echo "  - etcd datastore removed"
echo "  - k3s cluster VMs destroyed"
echo "  - Local artifacts cleaned up"
echo ""
echo "To redeploy GreenScale:"
echo "  1. Provision cluster: ./setup/provision-k3s-cluster.sh"
echo "  2. Build and load images: ./load-images-to-k3s.sh --build"
echo "  3. Deploy everything: ./setup/deploy-greenscale-cluster.sh"
echo ""
