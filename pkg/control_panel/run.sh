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

# Start port-forward for workload-simulator in background
echo -e "${YELLOW}Starting port-forward for workload-simulator...${NC}"

# Kill any existing port-forwards on 8100
pkill -f "port-forward.*workload-simulator" 2>/dev/null || true

# Start new port-forward
kubectl --kubeconfig "$KUBECONFIG" -n default port-forward svc/workload-simulator 8100:8100 &
PF_PID=$!

# Store PID for cleanup
echo $PF_PID > /tmp/control-panel-pf.pid

# Give it time to establish
sleep 2

if ps -p $PF_PID > /dev/null; then
    echo -e "${GREEN}✓ Port-forward established (PID: $PF_PID)${NC}"
else
    echo -e "${RED}ERROR: Port-forward failed${NC}"
    exit 1
fi

echo ""
echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}Control Panel Starting...${NC}"
echo -e "${BLUE}========================================${NC}"
echo ""
echo -e "Dashboard: ${GREEN}http://localhost:8200${NC}"
echo -e "API Docs:  ${GREEN}http://localhost:8200/docs${NC}"
echo ""
echo -e "${YELLOW}Press Ctrl+C to stop${NC}"
echo ""

# Cleanup function
cleanup() {
    echo ""
    echo -e "${YELLOW}Shutting down...${NC}"
    if [ -f /tmp/control-panel-pf.pid ]; then
        PF_PID=$(cat /tmp/control-panel-pf.pid)
        kill $PF_PID 2>/dev/null || true
        rm /tmp/control-panel-pf.pid
        echo -e "${GREEN}✓ Port-forward stopped${NC}"
    fi
    echo -e "${GREEN}✓ Control Panel stopped${NC}"
}

trap cleanup EXIT INT TERM

# Run the control panel
export KUBECONFIG
export PORT=8200
export WORKLOAD_SIMULATOR_URL="http://localhost:8100"

python main.py
