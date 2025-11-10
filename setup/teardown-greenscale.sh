#!/bin/bash

# GreenScale Complete Teardown Script
# This script removes all GreenScale resources in the correct order

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KUBECONFIG_PATH="${SCRIPT_DIR}/../k3s-kubeconfig.yaml"

echo "=================================================="
echo "GreenScale Complete Teardown"
echo "=================================================="
echo ""

# Check if kubeconfig exists
if [ ! -f "$KUBECONFIG_PATH" ]; then
    echo "WARNING: kubeconfig not found at $KUBECONFIG_PATH"
    echo "Skipping Kubernetes resource cleanup"
    echo ""
else
    echo "Step 1: Deleting GreenScale workloads from Kubernetes"
    echo "------------------------------------------------------"

    if kubectl --kubeconfig "$KUBECONFIG_PATH" get namespace greenscale &> /dev/null; then
        kubectl --kubeconfig "$KUBECONFIG_PATH" delete -f "${SCRIPT_DIR}/../deploy/k8s/k8s-greenscale.yaml" --ignore-not-found --timeout=60s || true
        echo "✓ GreenScale services deleted"
    else
        echo "⊘ GreenScale namespace not found, skipping"
    fi
    echo ""

    echo "Step 2: Deleting monitoring stack"
    echo "------------------------------------------------------"

    if kubectl --kubeconfig "$KUBECONFIG_PATH" get namespace monitoring &> /dev/null; then
        kubectl --kubeconfig "$KUBECONFIG_PATH" delete -f "${SCRIPT_DIR}/../deploy/monitoring/servicemonitors.yaml" --ignore-not-found --timeout=30s || true

        # Try to uninstall Helm chart if it exists
        if command -v helm &> /dev/null; then
            helm --kubeconfig "$KUBECONFIG_PATH" uninstall monitoring -n monitoring --timeout=60s || true
        fi

        # Force delete monitoring namespace if it still exists
        kubectl --kubeconfig "$KUBECONFIG_PATH" delete namespace monitoring --timeout=60s --ignore-not-found || true
        echo "✓ Monitoring stack deleted"
    else
        echo "⊘ Monitoring namespace not found, skipping"
    fi
    echo ""

    echo "Step 3: Deleting etcd datastore"
    echo "------------------------------------------------------"

    if kubectl --kubeconfig "$KUBECONFIG_PATH" get namespace datastore &> /dev/null; then
        kubectl --kubeconfig "$KUBECONFIG_PATH" delete -f "${SCRIPT_DIR}/../deploy/k8s/etcd-official.yaml" --ignore-not-found --timeout=60s || true
        echo "✓ etcd datastore deleted"
    else
        echo "⊘ Datastore namespace not found, skipping"
    fi
    echo ""

    echo "Step 4: Deleting namespaces"
    echo "------------------------------------------------------"

    kubectl --kubeconfig "$KUBECONFIG_PATH" delete namespace greenscale --timeout=60s --ignore-not-found || true
    kubectl --kubeconfig "$KUBECONFIG_PATH" delete namespace datastore --timeout=60s --ignore-not-found || true
    kubectl --kubeconfig "$KUBECONFIG_PATH" delete namespace monitoring --timeout=60s --ignore-not-found || true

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
    "${SCRIPT_DIR}/../pkg/power_management_service/vmmanager_pb2.py"
    "${SCRIPT_DIR}/../pkg/power_management_service/vmmanager_pb2_grpc.py"
    "${SCRIPT_DIR}/../pkg/power_management_service/__pycache__"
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
echo "  1. Run: ./setup/provision-k3s-cluster.sh"
echo "  2. Run: ./setup/init-greenscale-nodes.sh"
echo "  3. Deploy: kubectl apply -f deploy/k8s/"
echo ""
