#!/bin/bash
# GreenScale Control Panel - Standalone Runner
#
# PURPOSE:
#   Run the Control Panel on the host machine (outside the cluster)
#   Sets up required port-forwards and starts the web dashboard
#
# USAGE:
#   ./run.sh                    # Run with default kubeconfig
#   KUBECONFIG=path ./run.sh    # Run with custom kubeconfig
#
# REQUIREMENTS:
#   - k3s cluster running
#   - kubectl access to cluster
#   - Python 3.11+ with dependencies installed
#
# OUTPUT:
#   - Control Panel at http://localhost:8200
#   - Port-forward for workload-simulator at localhost:8100
#   - Port-forward for consolidation-engine at localhost:50052
#

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

# Colors
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
RED='\033[0;31m'
NC='\033[0m'

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}GreenScale Control Panel (Standalone)${NC}"
echo -e "${BLUE}========================================${NC}"
echo ""

# Check if kubeconfig is set, otherwise use default
if [ -z "$KUBECONFIG" ]; then
    KUBECONFIG="$PROJECT_ROOT/k3s-kubeconfig.yaml"
    if [ ! -f "$KUBECONFIG" ]; then
        echo -e "${RED}ERROR: kubeconfig not found at $KUBECONFIG${NC}"
        echo "Please provision the cluster first: ./setup/deploy-all.sh"
        exit 1
    fi
    echo -e "${YELLOW}Using kubeconfig: $KUBECONFIG${NC}"
    export KUBECONFIG
fi

# Check if cluster is accessible
if ! kubectl get nodes &>/dev/null; then
    echo -e "${RED}ERROR: Cannot access k8s cluster${NC}"
    echo "Make sure the cluster is running and kubeconfig is valid"
    exit 1
fi

echo -e "${GREEN}✓ Cluster accessible${NC}"
echo ""

# Check if dependencies are installed
cd "$SCRIPT_DIR"

if [ ! -d "venv" ]; then
    echo -e "${YELLOW}Creating virtual environment...${NC}"
    python3 -m venv venv
fi

echo -e "${YELLOW}Installing dependencies...${NC}"
source venv/bin/activate
pip install -q -r requirements.txt

echo -e "${GREEN}✓ Dependencies installed${NC}"
echo ""

# Start port-forwards in background
echo -e "${YELLOW}Starting port-forwards...${NC}"

# Kill any existing port-forwards
pkill -f "port-forward.*workload-simulator" 2>/dev/null || true
pkill -f "port-forward.*consolidation-engine" 2>/dev/null || true

# Start port-forward for workload-simulator
kubectl --kubeconfig "$KUBECONFIG" -n default port-forward svc/workload-simulator 8100:8100 &
PF_WS_PID=$!

# Start port-forward for consolidation-engine
kubectl --kubeconfig "$KUBECONFIG" -n greenscale port-forward svc/consolidation-engine 50052:50052 &
PF_CE_PID=$!

# Store PIDs for cleanup
echo $PF_WS_PID > /tmp/control-panel-pf-ws.pid
echo $PF_CE_PID > /tmp/control-panel-pf-ce.pid

# Give them time to establish
sleep 2

# Check both port-forwards
WS_OK=false
CE_OK=false

if ps -p $PF_WS_PID > /dev/null; then
    echo -e "${GREEN}✓ Workload Simulator port-forward established (PID: $PF_WS_PID)${NC}"
    WS_OK=true
else
    echo -e "${RED}✗ Workload Simulator port-forward failed${NC}"
fi

if ps -p $PF_CE_PID > /dev/null; then
    echo -e "${GREEN}✓ Consolidation Engine port-forward established (PID: $PF_CE_PID)${NC}"
    CE_OK=true
else
    echo -e "${RED}✗ Consolidation Engine port-forward failed${NC}"
fi

if ! $WS_OK || ! $CE_OK; then
    echo -e "${RED}ERROR: One or more port-forwards failed${NC}"
    exit 1
fi

echo ""
echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}Control Panel Starting...${NC}"
echo -e "${BLUE}========================================${NC}"
echo ""
echo -e "Dashboard:               ${GREEN}http://localhost:8200${NC}"
echo -e "API Docs:                ${GREEN}http://localhost:8200/docs${NC}"
echo ""
echo -e "${YELLOW}Port-forwards active:${NC}"
echo -e "  Workload Simulator:    localhost:8100"
echo -e "  Consolidation Engine:  localhost:50052"
echo ""
echo -e "${YELLOW}Press Ctrl+C to stop${NC}"
echo ""

# Cleanup function
cleanup() {
    echo ""
    echo -e "${YELLOW}Shutting down...${NC}"

    # Stop workload-simulator port-forward
    if [ -f /tmp/control-panel-pf-ws.pid ]; then
        PF_WS_PID=$(cat /tmp/control-panel-pf-ws.pid)
        kill $PF_WS_PID 2>/dev/null || true
        rm /tmp/control-panel-pf-ws.pid
    fi

    # Stop consolidation-engine port-forward
    if [ -f /tmp/control-panel-pf-ce.pid ]; then
        PF_CE_PID=$(cat /tmp/control-panel-pf-ce.pid)
        kill $PF_CE_PID 2>/dev/null || true
        rm /tmp/control-panel-pf-ce.pid
    fi

    echo -e "${GREEN}✓ Port-forwards stopped${NC}"
    echo -e "${GREEN}✓ Control Panel stopped${NC}"
}

trap cleanup EXIT INT TERM

# Run the control panel
export KUBECONFIG
export PORT=8200
export WORKLOAD_SIMULATOR_URL="http://localhost:8100"

python main.py
