#!/bin/bash
# GreenScale Complete Deployment Script
#
# This script orchestrates the complete GreenScale deployment:
#   1. Deploys etcd datastore
#   2. Initializes HVAC zones in etcd (with port-forward)
#   3. Deploys GreenScale services
#   4. Initializes nodes in power management service (with port-forward)
#   5. Deploys monitoring stack (Prometheus, Grafana, ServiceMonitors)
#
# Prerequisites:
#   - k3s cluster running (use provision-k3s-cluster.sh first)
#   - Docker images built and loaded (use load-images-to-k3s.sh)
#   - kubectl, helm available
#
# Usage:
#   ./setup/deploy-greenscale-cluster.sh [options]
#
# Options:
#   --skip-monitoring      Skip Prometheus/Grafana deployment
#   --clean                Clean up existing deployment first
#   --help                 Show this help message

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
KUBECONFIG_PATH="${PROJECT_ROOT}/k3s-kubeconfig.yaml"

# Command line options
SKIP_MONITORING=false
CLEAN_DEPLOY=false

# Color codes
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Detect if running in WSL
IS_WSL=false
if grep -qi microsoft /proc/version 2>/dev/null; then
  IS_WSL=true
fi

# Parse command line arguments
while [[ $# -gt 0 ]]; do
  case $1 in
    --skip-monitoring)
      SKIP_MONITORING=true
      shift
      ;;
    --clean)
      CLEAN_DEPLOY=true
      shift
      ;;
    --help)
      echo "Usage: $0 [options]"
      echo ""
      echo "Options:"
      echo "  --skip-monitoring    Skip Prometheus/Grafana deployment"
      echo "  --clean              Clean up existing deployment first"
      echo "  --help               Show this help message"
      exit 0
      ;;
    *)
      echo "Unknown option: $1"
      echo "Use --help for usage information"
      exit 1
      ;;
  esac
done

# Function to convert WSL path to Windows path
wsl_to_windows_path() {
  local wsl_path="$1"
  if [[ "$IS_WSL" == "true" ]]; then
    wslpath -w "$wsl_path" 2>/dev/null || echo "$wsl_path"
  else
    echo "$wsl_path"
  fi
}

# Detect kubectl command
if command -v kubectl.exe &> /dev/null; then
    KUBECTL_CMD="kubectl.exe"
elif command -v kubectl &> /dev/null; then
    KUBECTL_CMD="kubectl"
else
    echo -e "${RED}✗${NC} kubectl not found"
    echo "Please install kubectl or ensure it's in your PATH"
    exit 1
fi

# Detect helm command
if command -v helm.exe &> /dev/null; then
    HELM_CMD="helm.exe"
elif command -v helm &> /dev/null; then
    HELM_CMD="helm"
else
    echo -e "${RED}✗${NC} helm not found"
    echo "Please install helm or ensure it's in your PATH"
    exit 1
fi

# Function to get kubeconfig path for kubectl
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

KUBECONFIG_ARG="$(get_kubeconfig_for_kubectl)"

# Port-forward PID files
PMS_PF_PID_FILE="/tmp/greenscale-pms-pf.pid"
ETCD_PF_PID_FILE="/tmp/greenscale-etcd-pf.pid"

# Cleanup function for PMS port-forward
cleanup_pms_port_forward() {
    if [ -f "$PMS_PF_PID_FILE" ]; then
        local pf_pid=$(cat "$PMS_PF_PID_FILE")
        if ps -p $pf_pid > /dev/null 2>&1; then
            echo ""
            echo -e "${YELLOW}Stopping PMS port-forward (PID: $pf_pid)...${NC}"
            kill $pf_pid 2>/dev/null || true
            sleep 1

            # Force kill if still running
            if ps -p $pf_pid > /dev/null 2>&1; then
                kill -9 $pf_pid 2>/dev/null || true
            fi
        fi
        rm -f "$PMS_PF_PID_FILE"
    fi
}

# Cleanup function for etcd port-forward
cleanup_etcd_port_forward() {
    if [ -f "$ETCD_PF_PID_FILE" ]; then
        local pf_pid=$(cat "$ETCD_PF_PID_FILE")
        if ps -p $pf_pid > /dev/null 2>&1; then
            echo ""
            echo -e "${YELLOW}Stopping etcd port-forward (PID: $pf_pid)...${NC}"
            kill $pf_pid 2>/dev/null || true
            sleep 1

            # Force kill if still running
            if ps -p $pf_pid > /dev/null 2>&1; then
                kill -9 $pf_pid 2>/dev/null || true
            fi
        fi
        rm -f "$ETCD_PF_PID_FILE"
    fi
}

# Cleanup all port-forwards
cleanup_all_port_forwards() {
    cleanup_pms_port_forward
    cleanup_etcd_port_forward
}

# Register cleanup on exit
trap cleanup_all_port_forwards EXIT INT TERM

# Function to print section header
print_header() {
    echo ""
    echo "=================================================="
    echo "$1"
    echo "=================================================="
}

# Function to check prerequisites
check_prerequisites() {
    print_header "Step 1: Checking Prerequisites"

    # Check kubeconfig exists
    if [ ! -f "$KUBECONFIG_PATH" ]; then
        echo -e "${RED}✗${NC} Kubeconfig not found at $KUBECONFIG_PATH"
        echo "Please run provision-k3s-cluster.sh first"
        exit 1
    fi
    echo -e "${GREEN}✓${NC} Kubeconfig found"

    # Check k3s cluster is accessible
    if ! $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" get nodes &> /dev/null; then
        echo -e "${RED}✗${NC} Cannot connect to k3s cluster"
        echo "Please ensure k3s cluster is running"
        exit 1
    fi
    echo -e "${GREEN}✓${NC} k3s cluster is accessible"

    # Check curl is available (needed for init script)
    if ! command -v curl &> /dev/null; then
        echo -e "${RED}✗${NC} curl not found"
        echo "Please install curl"
        exit 1
    fi
    echo -e "${GREEN}✓${NC} curl is available"

    echo -e "${GREEN}✓${NC} All prerequisites met"
}

# Function to wait for deployment to be ready
wait_for_deployment() {
    local namespace=$1
    local deployment=$2
    local max_attempts=60

    echo "Waiting for $deployment in $namespace to be ready..."

    local attempt=0
    while [ $attempt -lt $max_attempts ]; do
        local ready=$($KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" \
            get deployment -n "$namespace" "$deployment" \
            -o jsonpath='{.status.conditions[?(@.type=="Available")].status}' 2>/dev/null || echo "False")

        if [ "$ready" == "True" ]; then
            echo -e "${GREEN}✓${NC} $deployment is ready"
            return 0
        fi

        attempt=$((attempt + 1))
        sleep 2
    done

    echo -e "${RED}✗${NC} Timeout waiting for $deployment"
    return 1
}

# Function to wait for pods to be ready
wait_for_pods() {
    local namespace=$1
    local label_selector=$2
    local deployment_name=$3

    echo "Waiting for pods in $namespace with labels $label_selector..."

    if $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" \
        wait --for=condition=ready pod \
        -l "$label_selector" \
        -n "$namespace" \
        --timeout=300s > /dev/null 2>&1; then
        echo -e "${GREEN}✓${NC} $deployment_name pods are ready"
        return 0
    else
        echo -e "${RED}✗${NC} Timeout waiting for $deployment_name pods"
        return 1
    fi
}

# Function to clean up existing deployment
cleanup_existing_deployment() {
    print_header "Cleaning Up Existing GreenScale Deployment"

    echo "This will remove GreenScale services, etcd, and monitoring stack"
    echo "VMs and k3s cluster will be preserved"
    echo ""

    # Check if namespaces exist
    local has_greenscale=false
    local has_datastore=false
    local has_monitoring=false

    if $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" get namespace greenscale &> /dev/null; then
        has_greenscale=true
    fi

    if $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" get namespace datastore &> /dev/null; then
        has_datastore=true
    fi

    if $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" get namespace monitoring &> /dev/null; then
        has_monitoring=true
    fi

    # Delete GreenScale services
    if [ "$has_greenscale" == "true" ]; then
        echo "Deleting GreenScale services..."
        $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" delete -f "$(get_path_for_kubectl "${PROJECT_ROOT}/deploy/k8s/k8s-greenscale.yaml")" --ignore-not-found=true
        echo -e "${GREEN}✓${NC} GreenScale services deleted"
    else
        echo -e "${YELLOW}⚠${NC} Namespace 'greenscale' not found, skipping"
    fi

    # Delete etcd datastore
    if [ "$has_datastore" == "true" ]; then
        echo "Deleting etcd datastore..."
        $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" delete -f "$(get_path_for_kubectl "${PROJECT_ROOT}/deploy/k8s/etcd-official.yaml")" --ignore-not-found=true
        echo -e "${GREEN}✓${NC} etcd datastore deleted"
    else
        echo -e "${YELLOW}⚠${NC} Namespace 'datastore' not found, skipping"
    fi

    # Delete monitoring stack
    if [ "$has_monitoring" == "true" ]; then
        echo "Deleting monitoring stack..."

        # Delete ServiceMonitors and dashboards
        $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" delete -k "$(get_path_for_kubectl "${PROJECT_ROOT}/deploy/monitoring/")" --ignore-not-found=true

        # Uninstall Helm release
        if $HELM_CMD list -n monitoring --kubeconfig "$KUBECONFIG_ARG" 2>/dev/null | grep -q "monitoring"; then
            $HELM_CMD uninstall monitoring -n monitoring --kubeconfig "$KUBECONFIG_ARG"
            echo -e "${GREEN}✓${NC} Monitoring stack uninstalled"
        else
            echo -e "${YELLOW}⚠${NC} Monitoring Helm release not found, skipping"
        fi
    else
        echo -e "${YELLOW}⚠${NC} Namespace 'monitoring' not found, skipping"
    fi

    # Delete namespaces
    echo ""
    echo "Deleting namespaces..."
    local namespaces_to_delete=""

    if [ "$has_greenscale" == "true" ]; then
        namespaces_to_delete="$namespaces_to_delete greenscale"
    fi

    if [ "$has_datastore" == "true" ]; then
        namespaces_to_delete="$namespaces_to_delete datastore"
    fi

    if [ "$has_monitoring" == "true" ]; then
        namespaces_to_delete="$namespaces_to_delete monitoring"
    fi

    if [ -n "$namespaces_to_delete" ]; then
        $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" delete namespace $namespaces_to_delete --wait=true --timeout=120s
        echo -e "${GREEN}✓${NC} Namespaces deleted"
    else
        echo -e "${YELLOW}⚠${NC} No namespaces to delete"
    fi

    echo ""
    echo -e "${GREEN}✓${NC} Cleanup completed (VMs and k3s cluster preserved)"
    echo "Waiting 5 seconds before redeployment..."
    sleep 5
}

# Function to deploy etcd
deploy_etcd() {
    print_header "Step 2: Deploying etcd Datastore"

    echo "Applying etcd manifest..."
    $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" apply -f "$(get_path_for_kubectl "${PROJECT_ROOT}/deploy/k8s/etcd-official.yaml")"

    echo "Waiting for etcd to be ready..."
    wait_for_pods "datastore" "app=etcd" "etcd"

    # Additional wait to ensure etcd is fully operational
    sleep 5

    echo -e "${GREEN}✓${NC} etcd deployed successfully"
}

# Function to start etcd port-forward
start_etcd_port_forward() {
    print_header "Step 3: Setting Up Port-Forward for HVAC Zone Initialization"

    echo "Starting port-forward for etcd..."

    # Start port-forward in background
    $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" \
        -n datastore port-forward svc/etcd 2379:2379 \
        > /tmp/greenscale-etcd-pf.log 2>&1 &

    local pf_pid=$!
    echo $pf_pid > "$ETCD_PF_PID_FILE"

    echo "Port-forward started (PID: $pf_pid)"

    # Wait for port-forward to be ready
    echo "Waiting for port-forward to be accessible..."
    local max_attempts=30
    local attempt=0
    while [ $attempt -lt $max_attempts ]; do
        if curl -s -f "http://localhost:2379/health" > /dev/null 2>&1; then
            echo -e "${GREEN}✓${NC} etcd port-forward is ready"
            return 0
        fi

        # Check if process is still running
        if ! ps -p $pf_pid > /dev/null 2>&1; then
            echo -e "${RED}✗${NC} Port-forward process died"
            cat /tmp/greenscale-etcd-pf.log
            return 1
        fi

        attempt=$((attempt + 1))
        sleep 1
    done

    echo -e "${RED}✗${NC} etcd port-forward timeout"
    return 1
}

# Function to initialize HVAC zones
initialize_hvac_zones() {
    print_header "Step 4: Initializing HVAC Zones"

    echo "Running init-hvac-zones.sh..."

    # Set environment variable for etcd endpoints
    export ETCD_ENDPOINTS="localhost:2379"

    if bash "${SCRIPT_DIR}/init-hvac-zones.sh"; then
        echo -e "${GREEN}✓${NC} HVAC zones initialized successfully"
    else
        echo -e "${RED}✗${NC} HVAC zone initialization failed"
        return 1
    fi
}

# Function to deploy GreenScale services
deploy_greenscale_services() {
    print_header "Step 5: Deploying GreenScale Services"

    echo "Applying GreenScale manifests..."
    $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" apply -f "$(get_path_for_kubectl "${PROJECT_ROOT}/deploy/k8s/k8s-greenscale.yaml")"

    echo ""
    echo "Waiting for GreenScale services to be ready..."

    # Wait for all deployments to be ready
    wait_for_deployment "greenscale" "decision-engine"
    wait_for_deployment "greenscale" "consolidation-engine"
    wait_for_deployment "greenscale" "sustainability-signals"
    wait_for_deployment "greenscale" "power-management-service"
    wait_for_deployment "greenscale" "bms-data-feeder"

    echo -e "${GREEN}✓${NC} All GreenScale services deployed successfully"
}

# Function to start port-forward
start_pms_port_forward() {
    print_header "Step 6: Setting Up Port-Forward for Node Initialization"

    echo "Starting port-forward for power-management-service..."

    # Start port-forward in background
    $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" \
        -n greenscale port-forward svc/power-management-service 8080:8000 \
        > /tmp/greenscale-pms-pf.log 2>&1 &

    local pf_pid=$!
    echo $pf_pid > "$PMS_PF_PID_FILE"

    echo "Port-forward started (PID: $pf_pid)"

    # Wait for port-forward to be ready
    echo "Waiting for port-forward to be accessible..."
    local max_attempts=30
    local attempt=0
    while [ $attempt -lt $max_attempts ]; do
        if curl -s -f "http://localhost:8080/health" > /dev/null 2>&1; then
            echo -e "${GREEN}✓${NC} Port-forward is ready"
            return 0
        fi

        # Check if process is still running
        if ! ps -p $pf_pid > /dev/null 2>&1; then
            echo -e "${RED}✗${NC} Port-forward process died"
            cat /tmp/greenscale-pms-pf.log
            return 1
        fi

        attempt=$((attempt + 1))
        sleep 1
    done

    echo -e "${RED}✗${NC} Port-forward timeout"
    return 1
}

# Function to initialize nodes
initialize_nodes() {
    print_header "Step 7: Initializing GreenScale Nodes"

    echo "Running init-greenscale-nodes.sh..."

    # Set environment variable for PMS URL
    export PMS_URL="http://localhost:8080"

    if bash "${SCRIPT_DIR}/init-greenscale-nodes.sh"; then
        echo -e "${GREEN}✓${NC} Nodes initialized successfully"
    else
        echo -e "${RED}✗${NC} Node initialization failed"
        return 1
    fi
}

# Function to deploy monitoring stack
deploy_monitoring() {
    print_header "Step 8: Deploying Monitoring Stack"

    echo "Adding Prometheus Helm repository..."
    $HELM_CMD repo add prometheus-community https://prometheus-community.github.io/helm-charts 2>/dev/null || true
    $HELM_CMD repo update

    echo ""
    echo "Installing kube-prometheus-stack..."
    if $HELM_CMD list -n monitoring --kubeconfig "$KUBECONFIG_ARG" 2>/dev/null | grep -q "monitoring"; then
        echo -e "${YELLOW}⚠${NC} Monitoring stack already installed, skipping"
    else
        $HELM_CMD install monitoring prometheus-community/kube-prometheus-stack \
            -n monitoring --create-namespace --kubeconfig "$KUBECONFIG_ARG"

        echo "Waiting for Grafana to be ready..."
        wait_for_deployment "monitoring" "monitoring-grafana"
    fi

    echo ""
    echo "Deploying ServiceMonitors and Dashboards with Kustomize..."
    $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" apply -k "$(get_path_for_kubectl "${PROJECT_ROOT}/deploy/monitoring/")"

    echo -e "${GREEN}✓${NC} Monitoring stack deployed successfully"
}

# Function to verify deployment
verify_deployment() {
    print_header "Step 9: Verifying Deployment"

    echo "Checking GreenScale pods..."
    $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" get pods -n greenscale

    echo ""
    echo "Checking etcd pods..."
    $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" get pods -n datastore

    if [ "$SKIP_MONITORING" != "true" ]; then
        echo ""
        echo "Checking monitoring pods..."
        $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" get pods -n monitoring -l app.kubernetes.io/name=grafana
    fi

    echo ""
    echo -e "${GREEN}✓${NC} Deployment verification complete"
}

# Function to print summary and next steps
print_summary() {
    print_header "Deployment Complete! 🎉"

    echo -e "${GREEN}GreenScale has been successfully deployed!${NC}"
    echo ""
    echo "Next steps:"
    echo ""
    echo "1. Check pod status:"
    echo "   $KUBECTL_CMD --kubeconfig $KUBECONFIG_ARG get pods -n greenscale"
    echo ""
    echo "2. Check registered nodes:"
    echo "   $KUBECTL_CMD --kubeconfig $KUBECONFIG_ARG -n greenscale port-forward svc/power-management-service 8080:8000 &"
    echo "   curl http://localhost:8080/nodes"
    echo ""

    if [ "$SKIP_MONITORING" != "true" ]; then
        echo "3. Access Grafana:"
        echo "   $KUBECTL_CMD --kubeconfig $KUBECONFIG_ARG -n monitoring port-forward svc/monitoring-grafana 3000:80"
        echo "   Open: http://localhost:3000"
        echo ""
        echo "   Get Grafana password:"
        echo "   $KUBECTL_CMD --kubeconfig $KUBECONFIG_ARG -n monitoring get secret monitoring-grafana -o jsonpath=\"{.data.admin-password}\" | base64 -d ; echo"
        echo ""
    fi

    echo "4. Check logs:"
    echo "   $KUBECTL_CMD --kubeconfig $KUBECONFIG_ARG logs -n greenscale deploy/decision-engine -f"
    echo ""
    echo "=================================================="
}

# Main execution flow
main() {
    echo "=================================================="
    echo "GreenScale Complete Deployment"
    echo "=================================================="
    echo ""
    echo "Configuration:"
    echo "  Kubeconfig: $KUBECONFIG_PATH"
    echo "  kubectl: $KUBECTL_CMD"
    echo "  helm: $HELM_CMD"
    echo "  WSL mode: $IS_WSL"
    echo "  Skip monitoring: $SKIP_MONITORING"
    echo "  Clean deploy: $CLEAN_DEPLOY"

    # Clean up if requested
    if [ "$CLEAN_DEPLOY" == "true" ]; then
        cleanup_existing_deployment
    fi

    # Execute deployment steps
    check_prerequisites
    deploy_etcd
    start_etcd_port_forward
    initialize_hvac_zones
    cleanup_etcd_port_forward
    deploy_greenscale_services
    start_pms_port_forward
    initialize_nodes
    cleanup_pms_port_forward

    if [ "$SKIP_MONITORING" != "true" ]; then
        deploy_monitoring
    else
        echo ""
        echo -e "${YELLOW}⚠${NC} Skipping monitoring stack deployment"
    fi

    verify_deployment
    print_summary
}

# Run main function
main
