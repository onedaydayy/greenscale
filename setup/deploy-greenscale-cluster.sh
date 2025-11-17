#!/bin/bash
# GreenScale Complete Cluster Deployment
#
# PURPOSE:
#   Orchestrates end-to-end GreenScale deployment with 12 automated steps
#   - Deploys etcd datastore and initializes HVAC zones
#   - Deploys all GreenScale microservices (7 services)
#   - Auto-detects host IP and configures vmEngine connectivity
#   - Registers nodes in Power Management Service with HVAC mappings
#   - Deploys kube-prometheus-stack monitoring with custom dashboards
#
# DEPLOYMENT FLOW:
#   Step 1/3: ./setup/provision-k3s-cluster.sh
#   Step 2/3: ./setup/load-images-to-k3s.sh --build --no-cache
#   Step 3/3: ./setup/deploy-greenscale-cluster.sh  <- YOU ARE HERE
#
# USAGE:
#   ./setup/deploy-greenscale-cluster.sh              # Standard deployment
#   ./setup/deploy-greenscale-cluster.sh --clean      # Clean and redeploy
#   ./setup/deploy-greenscale-cluster.sh --skip-monitoring  # Skip Grafana/Prometheus
#   ./setup/deploy-greenscale-cluster.sh --verify-all # Run comprehensive checks
#
# OPTIONS:
#   --skip-monitoring  Skip Prometheus/Grafana deployment
#   --clean            Clean up existing deployment first
#   --verify-all       Run comprehensive verification including metrics
#   --help             Show this help message
#
# PREREQUISITES:
#   - k3s cluster running (provision-k3s-cluster.sh)
#   - Docker images loaded to k3s nodes (load-images-to-k3s.sh)
#   - kubectl, helm, curl, jq installed
#   - k3s-kubeconfig.yaml in project root
#
# DEPLOYMENT STEPS:
#   1. Check prerequisites (kubeconfig, cluster access)
#   2. Deploy etcd datastore (single-node, datastore namespace)
#   3. Port-forward etcd (localhost:2379)
#   4. Initialize HVAC zones (3 zones + default)
#   5. Deploy Predictive Engine PVC (local-path storage)
#   6. Deploy GreenScale services (greenscale namespace)
#   7. Auto-detect host IP and configure vmEngine Endpoints
#   8. Verify Predictive Engine (init container + model loading)
#   9. Port-forward Power Management Service (localhost:8080)
#   10. Initialize nodes (3 nodes with zone mappings)
#   11. Deploy monitoring stack (Helm + ServiceMonitors)
#   12. Verify deployment and display summary
#
# POST-DEPLOYMENT:
#   - All port-forwards are cleaned up automatically
#   - Services accessible via kubectl port-forward
#   - Grafana credentials: admin / (get via kubectl secret)

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
KUBECONFIG_PATH="${PROJECT_ROOT}/k3s-kubeconfig.yaml"

# Command line options
SKIP_MONITORING=false
CLEAN_DEPLOY=false
VERIFY_ALL=false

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
    --verify-all)
      VERIFY_ALL=true
      shift
      ;;
    --help)
      echo "Usage: $0 [options]"
      echo ""
      echo "Options:"
      echo "  --skip-monitoring       Skip Prometheus/Grafana deployment"
      echo "  --clean                 Clean up existing deployment first"
      echo "  --verify-all            Run comprehensive verification including metrics tests"
      echo "  --help                  Show this help message"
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

# Function to check model training
check_model_training() {
    local model_path="${PROJECT_ROOT}/pkg/predictive_scaling_engine/model.pkl"

    echo ""
    echo "Checking predictive scaling model..."

    if [ -f "$model_path" ]; then
        echo -e "${GREEN}✓${NC} Model file found at $model_path"
        echo -e "${YELLOW}Note:${NC} Local model will be ignored - init container will create model in PVC"
        return 0
    fi

    echo -e "${YELLOW}⚠${NC} Model file not found at $model_path"
    echo "Note: Init container will create model automatically in PVC on first deployment"
    echo ""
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

    # Check model training
    check_model_training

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

# Function to deploy Predictive Engine PVC
deploy_predictive_engine_pvc() {
    print_header "Step 5: Deploying Predictive Scaling Engine PVC"

    echo "Applying PVC manifest..."
    $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" apply -f "$(get_path_for_kubectl "${PROJECT_ROOT}/deploy/k8s/predictive-engine-pvc.yaml")"

    echo "Verifying PVC creation..."
    local max_attempts=10
    local attempt=0

    while [ $attempt -lt $max_attempts ]; do
        # Check if PVC exists
        if $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" get pvc -n greenscale predictive-model-storage &> /dev/null; then
            local pvc_status=$($KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" \
                get pvc -n greenscale predictive-model-storage \
                -o jsonpath='{.status.phase}' 2>/dev/null || echo "Unknown")

            echo -e "${GREEN}✓${NC} PVC created successfully"
            echo "   Name: predictive-model-storage"
            echo "   Status: $pvc_status"
            echo "   Storage Class: local-path"
            echo "   Access Mode: ReadWriteMany"

            # Check if it's waiting for first consumer (this is expected behavior for local-path)
            if [ "$pvc_status" == "Pending" ]; then
                echo ""
                echo -e "${YELLOW}Note:${NC} PVC is pending because local-path storage uses WaitForFirstConsumer binding mode"
                echo "      PVC will bind automatically when predictive-scaling-engine pods are deployed"
            elif [ "$pvc_status" == "Bound" ]; then
                local pvc_capacity=$($KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" \
                    get pvc -n greenscale predictive-model-storage \
                    -o jsonpath='{.status.capacity.storage}' 2>/dev/null || echo "Unknown")
                echo "   Capacity: $pvc_capacity"
            fi

            return 0
        fi

        attempt=$((attempt + 1))
        sleep 1
    done

    echo -e "${RED}✗${NC} Failed to create PVC"
    return 1
}

# Function to deploy GreenScale services
deploy_greenscale_services() {
    print_header "Step 6: Deploying GreenScale Services"

    # Skip vmEngine host service if it doesn't exist (optional for Windows)
    if [ -f "${PROJECT_ROOT}/deploy/k8s/vmengine-host-service.yaml" ]; then
        echo "Applying vmEngine host service (for Windows host access)..."
        $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" apply -f "$(get_path_for_kubectl "${PROJECT_ROOT}/deploy/k8s/vmengine-host-service.yaml")"
        echo -e "${GREEN}✓${NC} vmEngine host service deployed"
    else
        echo "⊘ Skipping vmEngine host service (not needed on Linux)"
    fi

    echo ""
    echo "Applying GreenScale manifests..."
    $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" apply -f "$(get_path_for_kubectl "${PROJECT_ROOT}/deploy/k8s/k8s-greenscale.yaml")"

    echo ""
    echo "Detecting host IP for vmEngine connectivity..."

    # vmEngine Connectivity Configuration
    # ------------------------------------
    # vmEngine runs on the host machine (not in Kubernetes) and provides VM lifecycle
    # management via gRPC. The power-management-service needs to connect to it.
    #
    # Solution: Kubernetes Service + Endpoints pattern
    # - Service: vmengine.greenscale.svc.cluster.local:5209 (DNS-based, portable)
    # - Endpoints: Manually managed, points to host IP (auto-detected here)
    #
    # This approach avoids hardcoded IPs and works across different machines.
    # The Multipass bridge IP (mpqemubr0) is where k3s VMs can reach the host.

    # Detect the Multipass bridge IP (where k3s VMs connect)
    # Try mpqemubr0 first (standard Multipass bridge interface)
    VMENGINE_HOST_IP=$(ip -4 addr show mpqemubr0 2>/dev/null | grep -oP '(?<=inet\s)\d+(\.\d+){3}' || true)

    # Fallback: try to detect via routing table (get the source IP used to reach k3s nodes)
    if [ -z "$VMENGINE_HOST_IP" ]; then
        echo "⚠ mpqemubr0 interface not found, attempting fallback detection..."
        VMENGINE_HOST_IP=$(ip route get 1.1.1.1 2>/dev/null | grep -oP 'src \K\S+' || true)
    fi

    if [ -z "$VMENGINE_HOST_IP" ]; then
        echo -e "${RED}✗${NC} Failed to detect host IP for vmEngine"
        echo "Please manually update the vmengine Endpoints in the greenscale namespace"
        echo "Example: kubectl patch endpoints vmengine -n greenscale --type='json' -p='[{\"op\": \"replace\", \"path\": \"/subsets/0/addresses/0/ip\", \"value\":\"YOUR_IP\"}]'"
    else
        echo "Detected host IP: $VMENGINE_HOST_IP"
        echo "Updating vmEngine Endpoints..."

        # Update the vmengine Endpoints with the detected IP
        $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" patch endpoints vmengine -n greenscale \
            --type='json' \
            -p="[{\"op\": \"replace\", \"path\": \"/subsets/0/addresses/0/ip\", \"value\":\"$VMENGINE_HOST_IP\"}]"

        echo -e "${GREEN}✓${NC} vmEngine Endpoints updated to point to $VMENGINE_HOST_IP:5209"
        echo "   Services can now access vmEngine via: vmengine.greenscale.svc.cluster.local:5209"

        # Check firewall and prompt user to open port 5209
        echo ""
        echo -e "${YELLOW}⚠ IMPORTANT: Firewall Configuration Required${NC}"
        echo "For vmEngine to work properly, k3s VMs must be able to reach the host on port 5209."
        echo ""

        # Detect the Multipass bridge subnet
        MULTIPASS_SUBNET=$(ip -4 addr show mpqemubr0 2>/dev/null | grep -oP '(?<=inet\s)\d+(\.\d+){3}/\d+' | sed 's/\.[0-9]*\//.0\//' || echo "10.0.0.0/8")

        echo "If you have UFW firewall enabled, run this command:"
        echo -e "${BLUE}  sudo ufw allow from $MULTIPASS_SUBNET to any port 5209 comment 'vmEngine gRPC for k3s cluster'${NC}"
        echo ""
        echo "Alternatively, you can temporarily disable UFW (not recommended for production):"
        echo -e "${BLUE}  sudo ufw disable${NC}"
        echo ""
        echo -e "${YELLOW}Press Enter when you've configured the firewall, or Ctrl+C to exit...${NC}"
        read -r

        # Verify connectivity from a k3s node
        echo "Verifying vmEngine connectivity from k3s-master..."
        if multipass exec k3s-master -- bash -c "timeout 3 bash -c '</dev/tcp/$VMENGINE_HOST_IP/5209'" 2>/dev/null; then
            echo -e "${GREEN}✓${NC} vmEngine port 5209 is reachable from k3s-master"
        else
            echo -e "${RED}✗${NC} vmEngine port 5209 is NOT reachable from k3s-master"
            echo "Please check your firewall configuration and try again."
            echo "Command to allow access: sudo ufw allow from $MULTIPASS_SUBNET to any port 5209"
            echo ""
            echo -e "${YELLOW}Do you want to continue anyway? (y/N)${NC}"
            read -r response
            if [[ ! "$response" =~ ^[Yy]$ ]]; then
                echo "Exiting. Please configure firewall and run deployment again."
                exit 1
            fi
        fi
    fi

    echo ""
    echo "Waiting for GreenScale services to be ready (parallel check)..."

    # Wait for all deployments to be ready in a single kubectl wait command (more efficient)
    # Note: Only waiting for services in k8s-greenscale.yaml (8 total)
    # workload-simulator and control-panel are separate and not deployed by default
    $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" wait --for=condition=available \
        --timeout=300s \
        -n greenscale \
        deployment/decision-engine \
        deployment/consolidation-engine \
        deployment/sustainability-signals \
        deployment/power-management-service \
        deployment/bms-data-feeder \
        deployment/predictive-scaling-engine \
        deployment/power-monitor \
        deployment/greenscale-controller

    echo -e "${GREEN}✓${NC} All GreenScale services deployed successfully"
}

# Function to verify predictive scaling engine
verify_predictive_engine() {
    print_header "Step 8: Verifying Predictive Scaling Engine"

    echo "Checking init container logs..."

    # Get one of the pods
    local pod_name=$($KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" \
        get pods -n greenscale -l app=predictive-scaling-engine \
        -o jsonpath='{.items[0].metadata.name}' 2>/dev/null)

    if [ -z "$pod_name" ]; then
        echo -e "${RED}✗${NC} No predictive-scaling-engine pods found"
        return 1
    fi

    echo "   Pod: $pod_name"

    # Check init container logs
    local init_log=$($KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" \
        logs -n greenscale "$pod_name" -c model-init 2>/dev/null || echo "")

    if echo "$init_log" | grep -q "Initial model created"; then
        echo -e "${GREEN}✓${NC} Init container created initial model in PVC"
    elif echo "$init_log" | grep -q "already exists"; then
        echo -e "${GREEN}✓${NC} Init container found existing model in PVC"
    else
        echo -e "${YELLOW}⚠${NC} Could not verify init container model creation"
        echo "   (This may be normal if pod restarted)"
    fi

    # Check main container loaded model
    echo ""
    echo "Checking main container model loading..."

    local main_log=$($KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" \
        logs -n greenscale "$pod_name" -c predictive-scaling-engine 2>/dev/null | head -50 || echo "")

    if echo "$main_log" | grep -q "Model loaded successfully"; then
        local model_version=$(echo "$main_log" | grep "Model version:" | head -1 | awk '{print $NF}')
        local model_accuracy=$(echo "$main_log" | grep "Model accuracy:" | head -1 | awk '{print $NF}')

        echo -e "${GREEN}✓${NC} Main container loaded model successfully"
        echo "   Version: $model_version"
        echo "   Accuracy: $model_accuracy"
    else
        echo -e "${YELLOW}⚠${NC} Could not verify model loading in main container"
        echo "   Checking if service is running..."

        # Check if pod is ready
        local pod_ready=$($KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" \
            get pod -n greenscale "$pod_name" \
            -o jsonpath='{.status.conditions[?(@.type=="Ready")].status}' 2>/dev/null || echo "False")

        if [ "$pod_ready" == "True" ]; then
            echo -e "${GREEN}✓${NC} Pod is ready and running"
        else
            echo -e "${RED}✗${NC} Pod is not ready"
            return 1
        fi
    fi

    # Optional: Test metrics endpoint if --verify-all flag is set
    if [ "$VERIFY_ALL" == "true" ]; then
        echo ""
        echo "Testing metrics endpoint (--verify-all enabled)..."

        # Start port-forward in background
        $KUBECTL_CMD --kubeconfig "$KUBECONFIG_ARG" \
            -n greenscale port-forward "$pod_name" 9000:9000 \
            > /tmp/greenscale-pe-metrics-pf.log 2>&1 &

        local pf_pid=$!

        # Wait for port-forward
        sleep 3

        # Test metrics
        if curl -s -f "http://localhost:9000/metrics" | grep -q "predictive_scaling_model_accuracy"; then
            local accuracy=$(curl -s "http://localhost:9000/metrics" | grep "^predictive_scaling_model_accuracy " | awk '{print $2}')
            echo -e "${GREEN}✓${NC} Metrics endpoint responding"
            echo "   Model accuracy metric: $accuracy"
        else
            echo -e "${YELLOW}⚠${NC} Could not verify metrics endpoint"
        fi

        # Kill port-forward
        kill $pf_pid 2>/dev/null || true
    fi

    echo ""
    echo -e "${GREEN}✓${NC} Predictive scaling engine verification complete"
}

# Function to start port-forward
start_pms_port_forward() {
    print_header "Step 9: Setting Up Port-Forward for Node Initialization"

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
    print_header "Step 10: Initializing GreenScale Nodes"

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
    print_header "Step 11: Deploying Monitoring Stack"

    echo "Adding Prometheus Helm repository..."
    $HELM_CMD repo add prometheus-community https://prometheus-community.github.io/helm-charts 2>/dev/null || true
    $HELM_CMD repo update

    echo ""
    echo "Installing kube-prometheus-stack..."
    if $HELM_CMD list -n monitoring --kubeconfig "$KUBECONFIG_ARG" 2>/dev/null | grep -q "monitoring"; then
        echo -e "${YELLOW}⚠${NC} Monitoring stack already installed, skipping"
    else
        # Use helm values file to ensure monitoring pods run on core nodes only
        VALUES_FILE="$(get_path_for_kubectl "${PROJECT_ROOT}/deploy/monitoring/helm-values.yaml")"
        $HELM_CMD install monitoring prometheus-community/kube-prometheus-stack \
            -n monitoring --create-namespace --kubeconfig "$KUBECONFIG_ARG" \
            -f "$VALUES_FILE"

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
    print_header "Step 12: Verifying Deployment"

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
    echo "1. Verify vmEngine connectivity:"
    echo "   # Check vmEngine Service exists"
    echo "   $KUBECTL_CMD --kubeconfig $KUBECONFIG_ARG get svc -n greenscale vmengine"
    echo ""
    echo "   # Check vmEngine Endpoints (should point to host IP)"
    echo "   $KUBECTL_CMD --kubeconfig $KUBECONFIG_ARG get endpoints -n greenscale vmengine -o yaml"
    echo ""
    echo "   # Test DNS resolution from inside cluster"
    echo "   $KUBECTL_CMD --kubeconfig $KUBECONFIG_ARG run -it --rm debug --image=nicolaka/netshoot -n greenscale -- nslookup vmengine.greenscale.svc.cluster.local"
    echo ""
    echo "2. Check pod status:"
    echo "   $KUBECTL_CMD --kubeconfig $KUBECONFIG_ARG get pods -n greenscale"
    echo ""
    echo "3. Check registered nodes:"
    echo "   $KUBECTL_CMD --kubeconfig $KUBECONFIG_ARG -n greenscale port-forward svc/power-management-service 8080:8000 &"
    echo "   curl http://localhost:8080/nodes"
    echo ""
    echo "4. Check Predictive Scaling Engine:"
    echo "   # View PVC status"
    echo "   $KUBECTL_CMD --kubeconfig $KUBECONFIG_ARG get pvc -n greenscale predictive-model-storage"
    echo ""
    echo "   # Check init container logs (model creation)"
    echo "   $KUBECTL_CMD --kubeconfig $KUBECONFIG_ARG logs -n greenscale -l app=predictive-scaling-engine -c model-init"
    echo ""
    echo "   # Check main container logs (model loading)"
    echo "   $KUBECTL_CMD --kubeconfig $KUBECONFIG_ARG logs -n greenscale -l app=predictive-scaling-engine | grep 'Model loaded'"
    echo ""
    echo "   # Test predictions"
    echo "   $KUBECTL_CMD --kubeconfig $KUBECONFIG_ARG -n greenscale port-forward svc/predictive-scaling-engine 50054:50054 &"
    echo "   cd pkg/predictive_scaling_engine && python test_predictive.py"
    echo ""
    echo "   # Trigger manual retraining"
    echo "   $KUBECTL_CMD --kubeconfig $KUBECONFIG_ARG create job --from=cronjob/predictive-engine-retrain manual-retrain -n greenscale"
    echo ""

    if [ "$SKIP_MONITORING" != "true" ]; then
        echo "5. Access Grafana:"
        echo "   $KUBECTL_CMD --kubeconfig $KUBECONFIG_ARG -n monitoring port-forward svc/monitoring-grafana 3000:80"
        echo "   Open: http://localhost:3000"
        echo ""
        echo "   Get Grafana password:"
        echo "   $KUBECTL_CMD --kubeconfig $KUBECONFIG_ARG -n monitoring get secret monitoring-grafana -o jsonpath=\"{.data.admin-password}\" | base64 -d ; echo"
        echo ""
    fi

    echo "6. Check logs:"
    echo "   $KUBECTL_CMD --kubeconfig $KUBECONFIG_ARG logs -n greenscale deploy/decision-engine -f"
    echo "   $KUBECTL_CMD --kubeconfig $KUBECONFIG_ARG logs -n greenscale deploy/predictive-scaling-engine -f"
    echo "   $KUBECTL_CMD --kubeconfig $KUBECONFIG_ARG logs -n greenscale deploy/power-management-service -f | grep vmEngine"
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
    echo "  Verify all: $VERIFY_ALL"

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
    deploy_predictive_engine_pvc
    deploy_greenscale_services
    verify_predictive_engine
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
