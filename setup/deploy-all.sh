#!/bin/bash
# GreenScale One-Shot Deployment Script
#
# PURPOSE:
#   Complete end-to-end deployment of GreenScale system in one command
#   - Provisions k3s cluster VMs (core + optional customer VMs)
#   - Builds and loads Docker images to all nodes
#   - Deploys all GreenScale services, etcd, and monitoring stack
#   - Initializes HVAC zones and registers nodes
#
# USAGE:
#   ./setup/deploy-all.sh                          # Deploy with 1 customer VM (default)
#   ./setup/deploy-all.sh --customer-vms 2         # Deploy with 2 customer VMs
#   ./setup/deploy-all.sh --customer-vms 0         # Deploy without customer VMs
#   ./setup/deploy-all.sh --skip-build             # Skip Docker image rebuild
#   ./setup/deploy-all.sh --skip-monitoring        # Skip Grafana/Prometheus
#
# OPTIONS:
#   --customer-vms N       Number of customer VMs to provision (default: 1)
#   --skip-build           Skip Docker image build (use existing images)
#   --skip-monitoring      Skip monitoring stack deployment
#   --clean                Clean up existing deployment first
#   --help, -h             Show this help message
#
# PREREQUISITES:
#   - vmEngine service running (cd pkg/vmengine && dotnet run)
#   - Docker, kubectl, helm, grpcurl, multipass installed
#
# OUTPUT:
#   - Fully deployed GreenScale cluster ready for use
#   - k3s-kubeconfig.yaml in project root
#

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

# Default options
CUSTOMER_VMS=1
SKIP_BUILD=true
REBUILD=false
SKIP_MONITORING=false
CLEAN_DEPLOY=false

# Color codes for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# Parse command line arguments
while [[ $# -gt 0 ]]; do
  case $1 in
    --customer-vms)
      CUSTOMER_VMS="$2"
      shift 2
      ;;
    --rebuild)
      REBUILD=true
      SKIP_BUILD=false
      shift
      ;;
    --skip-build)
      SKIP_BUILD=true
      echo -e "${YELLOW}⚠  Warning: --skip-build is deprecated (this is now the default behavior)${NC}"
      echo "   Use --rebuild to force image rebuild"
      shift
      ;;
    --skip-monitoring)
      SKIP_MONITORING=true
      shift
      ;;
    --clean)
      CLEAN_DEPLOY=true
      shift
      ;;
    --help|-h)
      echo "Usage: $0 [options]"
      echo ""
      echo "Options:"
      echo "  --customer-vms N       Number of customer VMs to provision (default: 1)"
      echo "                         Set to 0 to deploy without customer VMs"
      echo "  --rebuild              Rebuild Docker images (default: use existing images)"
      echo "  --skip-monitoring      Skip Prometheus/Grafana deployment"
      echo "  --clean                Clean up existing deployment first"
      echo "  --help, -h             Show this help message"
      echo ""
      echo "Examples:"
      echo "  $0                          # Default: core cluster + 1 customer VM (use existing images)"
      echo "  $0 --customer-vms 2         # Deploy with 2 customer VMs"
      echo "  $0 --customer-vms 0         # Deploy without customer VMs"
      echo "  $0 --rebuild                # Rebuild all Docker images from scratch"
      echo "  $0 --clean --rebuild        # Clean and redeploy with fresh image builds"
      exit 0
      ;;
    *)
      echo -e "${RED}Unknown option: $1${NC}"
      echo "Use --help for usage information"
      exit 1
      ;;
  esac
done

# Function to print section header
print_header() {
    echo ""
    echo -e "${CYAN}================================================================================${NC}"
    echo -e "${CYAN}  $1${NC}"
    echo -e "${CYAN}================================================================================${NC}"
    echo ""
}

# Function to print step
print_step() {
    echo -e "${BLUE}[$1/4]${NC} ${GREEN}$2${NC}"
    echo ""
}

# Function to print error and exit
error_exit() {
    echo -e "${RED}✗ ERROR: $1${NC}"
    exit 1
}

# Change to project root
cd "$PROJECT_ROOT"

# Print deployment summary
print_header "GreenScale One-Shot Deployment"

echo -e "${YELLOW}Deployment Configuration:${NC}"
echo "  Customer VMs:       $CUSTOMER_VMS"
echo "  Rebuild Images:     $REBUILD"
echo "  Skip Monitoring:    $SKIP_MONITORING"
echo "  Clean Deploy:       $CLEAN_DEPLOY"
echo ""
echo -e "${YELLOW}This will deploy the complete GreenScale system:${NC}"
echo "  - k3s cluster (1 master + 2 agents + $CUSTOMER_VMS customer VMs)"
echo "  - All GreenScale microservices (7 services)"
echo "  - etcd datastore with HVAC zones"
if [ "$SKIP_MONITORING" == "false" ]; then
    echo "  - Prometheus + Grafana monitoring stack"
fi
echo ""
read -p "Continue? (y/N) " -n 1 -r
echo
if [[ ! $REPLY =~ ^[Yy]$ ]]; then
    echo "Deployment cancelled"
    exit 0
fi

# Clean up existing deployment if requested
if [ "$CLEAN_DEPLOY" == "true" ]; then
    print_header "Step 0: Cleaning Up Existing Deployment"

    if [ -f "${SCRIPT_DIR}/teardown-greenscale.sh" ]; then
        echo "Running teardown script..."
        bash "${SCRIPT_DIR}/teardown-greenscale.sh" || true
        echo ""
        echo -e "${GREEN}✓ Cleanup complete${NC}"
        echo "Waiting 5 seconds before starting fresh deployment..."
        sleep 5
    else
        echo -e "${YELLOW}⚠ Teardown script not found, skipping cleanup${NC}"
    fi
fi

# Step 1: Provision k3s cluster
print_step "1" "Provisioning k3s Cluster"

echo "Running: ./setup/provision-k3s-cluster.sh --customer-vms $CUSTOMER_VMS"
echo ""

if ! bash "${SCRIPT_DIR}/provision-k3s-cluster.sh" --customer-vms "$CUSTOMER_VMS"; then
    error_exit "Failed to provision k3s cluster"
fi

echo ""
echo -e "${GREEN}✓ k3s cluster provisioned successfully${NC}"
sleep 2

# Step 2: Build and load images
print_step "2" "Building and Loading Docker Images"

if [ "$REBUILD" == "true" ]; then
    echo "Rebuilding Docker images and loading to k3s nodes (--rebuild enabled)..."
    echo "This may take several minutes (parallelized for speed)..."
    echo ""

    if ! bash "${SCRIPT_DIR}/load-images-to-k3s.sh" --build --no-cache; then
        error_exit "Failed to build and load images"
    fi
else
    echo "Using existing Docker images (default behavior)"
    echo "Loading images to k3s nodes (parallelized for speed)..."
    echo ""

    if ! bash "${SCRIPT_DIR}/load-images-to-k3s.sh"; then
        error_exit "Failed to load images to k3s cluster"
    fi
fi

echo ""
echo -e "${GREEN}✓ Docker images loaded successfully${NC}"
sleep 2

# Step 3: Deploy GreenScale cluster
print_step "3" "Deploying GreenScale Services"

DEPLOY_ARGS=""
if [ "$SKIP_MONITORING" == "true" ]; then
    DEPLOY_ARGS="--skip-monitoring"
fi

echo "Running: ./setup/deploy-greenscale-cluster.sh $DEPLOY_ARGS"
echo ""

if ! bash "${SCRIPT_DIR}/deploy-greenscale-cluster.sh" $DEPLOY_ARGS; then
    error_exit "Failed to deploy GreenScale cluster"
fi

echo ""
echo -e "${GREEN}✓ GreenScale services deployed successfully${NC}"
sleep 2

# Step 4: Display deployment summary
print_header "Deployment Complete! 🎉"

echo -e "${GREEN}GreenScale has been successfully deployed!${NC}"
echo ""
echo -e "${YELLOW}Cluster Summary:${NC}"
echo "  - Core nodes: k3s-master, k3s-agent1, k3s-agent2"
if [ "$CUSTOMER_VMS" -gt 0 ]; then
    echo "  - Customer VMs: $CUSTOMER_VMS (k3s-client-1 to k3s-client-$CUSTOMER_VMS)"
fi
echo "  - GreenScale services: 7 microservices deployed"
echo "  - etcd datastore: Running with HVAC zones initialized"
if [ "$SKIP_MONITORING" == "false" ]; then
    echo "  - Monitoring: Prometheus + Grafana deployed"
fi
echo ""

echo -e "${YELLOW}Quick Start Commands:${NC}"
echo ""
echo "1. Check cluster status:"
echo "   kubectl --kubeconfig k3s-kubeconfig.yaml get nodes"
echo "   kubectl --kubeconfig k3s-kubeconfig.yaml get pods -n greenscale"
echo ""
echo "2. Check registered nodes in GreenScale:"
echo "   kubectl --kubeconfig k3s-kubeconfig.yaml -n greenscale port-forward svc/power-management-service 8080:8000 &"
echo "   curl http://localhost:8080/nodes | jq"
echo ""

if [ "$SKIP_MONITORING" == "false" ]; then
    echo "3. Access Grafana (admin / prom-operator):"
    echo "   kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring port-forward svc/monitoring-grafana 3000:80"
    echo "   Open: http://localhost:3000"
    echo ""
    echo "4. Access Prometheus:"
    echo "   kubectl --kubeconfig k3s-kubeconfig.yaml -n monitoring port-forward svc/monitoring-kube-prometheus-prometheus 9090:9090"
    echo "   Open: http://localhost:9090"
    echo ""
fi

if [ "$CUSTOMER_VMS" -gt 0 ]; then
    echo "5. Deploy test workloads to customer VMs:"
    echo "   kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/customer-namespace.yaml"
    echo "   kubectl --kubeconfig k3s-kubeconfig.yaml apply -f deploy/k8s/customer-test-workloads.yaml"
    echo ""
fi

echo -e "${YELLOW}Teardown:${NC}"
echo "   ./setup/master-teardown.sh              # Clean teardown (preserves Docker images)"
echo "   ./setup/master-teardown.sh --clean-docker  # Full cleanup (removes images too)"
echo ""

print_header "Deployment script finished successfully"
