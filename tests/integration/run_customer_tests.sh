#!/bin/bash
# Customer Deployment Test Runner
# This script orchestrates the complete test workflow for customer VM deployments

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color
BOLD='\033[1m'

# Configuration
KUBECONFIG=${KUBECONFIG:-"../../k3s-kubeconfig.yaml"}
PMS_URL=${PMS_URL:-"http://localhost:8080"}
DECISION_ENGINE_ADDR=${DECISION_ENGINE_ADDR:-"localhost:50051"}
CONSOLIDATION_ENGINE_ADDR=${CONSOLIDATION_ENGINE_ADDR:-"localhost:50052"}

echo -e "${BOLD}${BLUE}╔════════════════════════════════════════════════════════════════╗${NC}"
echo -e "${BOLD}${BLUE}║   GreenScale Customer Deployment Test Suite                   ║${NC}"
echo -e "${BOLD}${BLUE}╚════════════════════════════════════════════════════════════════╝${NC}"
echo ""

# Check prerequisites
check_prerequisites() {
    echo -e "${BLUE}Checking prerequisites...${NC}"

    # Check kubectl
    if ! command -v kubectl &> /dev/null; then
        echo -e "${RED}✗ kubectl not found${NC}"
        exit 1
    fi
    echo -e "${GREEN}✓ kubectl found${NC}"

    # Check Python 3
    if ! command -v python3 &> /dev/null; then
        echo -e "${RED}✗ python3 not found${NC}"
        exit 1
    fi
    echo -e "${GREEN}✓ python3 found${NC}"

    # Check kubeconfig exists
    if [ ! -f "$KUBECONFIG" ]; then
        echo -e "${RED}✗ kubeconfig not found at: $KUBECONFIG${NC}"
        exit 1
    fi
    echo -e "${GREEN}✓ kubeconfig found${NC}"

    # Check Python dependencies
    if ! python3 -c "import kubernetes" 2>/dev/null; then
        echo -e "${YELLOW}⚠ kubernetes Python module not found, installing...${NC}"
        pip3 install kubernetes requests --quiet
    fi
    echo -e "${GREEN}✓ Python dependencies available${NC}"

    echo ""
}

# Port forward PMS if not already accessible
setup_port_forwarding() {
    echo -e "${BLUE}Setting up port forwarding...${NC}"

    # Check if PMS is accessible at localhost:8080
    if curl -s -f "$PMS_URL/health" > /dev/null 2>&1; then
        echo -e "${GREEN}✓ PMS already accessible at $PMS_URL${NC}"
    else
        echo -e "${YELLOW}⚠ PMS not accessible, setting up port forwarding...${NC}"
        kubectl --kubeconfig "$KUBECONFIG" -n greenscale port-forward svc/power-management-service 8080:8000 > /dev/null 2>&1 &
        PORT_FORWARD_PID=$!
        echo "Port forward PID: $PORT_FORWARD_PID"

        # Wait for port forward to be ready
        for i in {1..10}; do
            if curl -s -f "$PMS_URL/health" > /dev/null 2>&1; then
                echo -e "${GREEN}✓ Port forwarding established${NC}"
                break
            fi
            sleep 1
        done
    fi

    echo ""
}

# Deploy customer namespace
deploy_customer_namespace() {
    echo -e "${BLUE}Deploying customer namespace...${NC}"

    kubectl --kubeconfig "$KUBECONFIG" apply -f ../../deploy/k8s/customer-namespace.yaml
    echo -e "${GREEN}✓ Customer namespace deployed${NC}"
    echo ""
}

# Register customer nodes
register_customer_nodes() {
    echo -e "${BLUE}Registering customer nodes in PMS...${NC}"

    cd ../../setup/customer-nodes
    python3 init_customer_nodes.py --pms-url "$PMS_URL" --verbose
    cd - > /dev/null

    echo -e "${GREEN}✓ Customer nodes registered${NC}"
    echo ""
}

# Deploy test workloads
deploy_test_workloads() {
    echo -e "${BLUE}Deploying test workloads...${NC}"

    kubectl --kubeconfig "$KUBECONFIG" apply -f ../../deploy/k8s/customer-test-workloads.yaml
    echo -e "${GREEN}✓ Test workloads deployed${NC}"
    echo ""
}

# Run integration tests
run_integration_tests() {
    echo -e "${BLUE}Running integration tests...${NC}"
    echo ""

    python3 test_customer_deployment.py \
        --kubeconfig "$KUBECONFIG" \
        --pms-url "$PMS_URL" \
        --decision-engine "$DECISION_ENGINE_ADDR" \
        --consolidation-engine "$CONSOLIDATION_ENGINE_ADDR" \
        --verbose

    TEST_EXIT_CODE=$?
    echo ""
    return $TEST_EXIT_CODE
}

# Check pod status
check_pod_status() {
    echo -e "${BLUE}Checking pod status in customer namespace...${NC}"
    kubectl --kubeconfig "$KUBECONFIG" get pods -n customer -o wide
    echo ""
}

# Show events
show_events() {
    echo -e "${BLUE}Recent events in customer namespace:${NC}"
    kubectl --kubeconfig "$KUBECONFIG" get events -n customer --sort-by='.lastTimestamp' | tail -20
    echo ""
}

# Cleanup function
cleanup() {
    echo -e "${YELLOW}Cleaning up...${NC}"

    # Kill port forward if we started it
    if [ ! -z "$PORT_FORWARD_PID" ]; then
        kill $PORT_FORWARD_PID 2>/dev/null || true
    fi

    echo -e "${GREEN}✓ Cleanup complete${NC}"
}

# Set trap for cleanup on exit
trap cleanup EXIT

# Main execution
main() {
    check_prerequisites
    setup_port_forwarding
    deploy_customer_namespace
    register_customer_nodes
    deploy_test_workloads

    # Wait a bit for pods to start scheduling
    echo -e "${BLUE}Waiting for pods to schedule (30 seconds)...${NC}"
    sleep 30

    check_pod_status
    show_events

    # Run tests
    if run_integration_tests; then
        echo -e "${BOLD}${GREEN}╔════════════════════════════════════════════════════════════════╗${NC}"
        echo -e "${BOLD}${GREEN}║   ✓ ALL TESTS PASSED                                           ║${NC}"
        echo -e "${BOLD}${GREEN}╚════════════════════════════════════════════════════════════════╝${NC}"
        exit 0
    else
        echo -e "${BOLD}${RED}╔════════════════════════════════════════════════════════════════╗${NC}"
        echo -e "${BOLD}${RED}║   ✗ TESTS FAILED                                               ║${NC}"
        echo -e "${BOLD}${RED}╚════════════════════════════════════════════════════════════════╝${NC}"
        exit 1
    fi
}

# Run main
main
