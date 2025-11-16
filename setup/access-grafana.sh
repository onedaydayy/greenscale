#!/usr/bin/env bash
set -euo pipefail

# Colors for output
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo ""
echo "================================================================================"
echo "  GreenScale Grafana Access"
echo "================================================================================"
echo ""

# Detect kubeconfig path (support running from project root or setup/)
if [[ -f "k3s-kubeconfig.yaml" ]]; then
    KUBECONFIG_PATH="k3s-kubeconfig.yaml"
elif [[ -f "../k3s-kubeconfig.yaml" ]]; then
    KUBECONFIG_PATH="../k3s-kubeconfig.yaml"
else
    echo "❌ Error: k3s-kubeconfig.yaml not found"
    echo "   Please run this script from the project root or setup/ directory"
    exit 1
fi

# Check if Grafana pod is running
echo "🔍 Checking Grafana deployment status..."
if ! kubectl --kubeconfig "$KUBECONFIG_PATH" get pods -n monitoring -l app.kubernetes.io/name=grafana &>/dev/null; then
    echo "❌ Error: Grafana is not deployed in the monitoring namespace"
    echo "   Please deploy the monitoring stack first"
    exit 1
fi

POD_STATUS=$(kubectl --kubeconfig "$KUBECONFIG_PATH" get pods -n monitoring -l app.kubernetes.io/name=grafana -o jsonpath='{.items[0].status.phase}' 2>/dev/null || echo "NotFound")

if [[ "$POD_STATUS" != "Running" ]]; then
    echo "❌ Error: Grafana pod is not running (status: $POD_STATUS)"
    echo "   Please check pod status with:"
    echo "   kubectl --kubeconfig $KUBECONFIG_PATH get pods -n monitoring -l app.kubernetes.io/name=grafana"
    exit 1
fi

echo "✅ Grafana pod is running"
echo ""

# Retrieve admin password
echo "🔑 Retrieving Grafana credentials..."
GRAFANA_PASSWORD=$(kubectl --kubeconfig "$KUBECONFIG_PATH" -n monitoring get secret monitoring-grafana -o jsonpath="{.data.admin-password}" 2>/dev/null | base64 -d)

if [[ -z "$GRAFANA_PASSWORD" ]]; then
    echo "❌ Error: Failed to retrieve Grafana password"
    echo "   Please check that the monitoring-grafana secret exists"
    exit 1
fi

echo ""
echo "================================================================================
  Grafana Credentials
================================================================================"
echo ""
printf "  ${BLUE}Username:${NC} ${GREEN}admin${NC}\n"
printf "  ${BLUE}Password:${NC} ${GREEN}%s${NC}\n" "$GRAFANA_PASSWORD"
echo ""
echo "================================================================================"
echo ""

# Check if port 3000 is already in use
if lsof -Pi :3000 -sTCP:LISTEN -t >/dev/null 2>&1; then
    echo "⚠️  Port 3000 is already in use"
    echo ""
    read -p "   Kill existing process and continue? (y/N): " -n 1 -r
    echo ""
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        PID=$(lsof -Pi :3000 -sTCP:LISTEN -t)
        kill "$PID" 2>/dev/null || true
        sleep 2
        echo "   ✅ Killed process $PID"
    else
        echo "   ❌ Cancelled. Please free port 3000 manually."
        exit 1
    fi
fi

# Start port-forward in background
echo "🚀 Starting port-forward to Grafana..."
kubectl --kubeconfig "$KUBECONFIG_PATH" -n monitoring port-forward svc/monitoring-grafana 3000:80 > /dev/null 2>&1 &
PF_PID=$!

# Wait a moment for port-forward to establish
sleep 2

# Check if port-forward is still running
if ! kill -0 $PF_PID 2>/dev/null; then
    echo "❌ Error: Port-forward failed to start"
    exit 1
fi

echo "✅ Port-forward established (PID: $PF_PID)"
echo ""
echo "================================================================================"
printf "  ${GREEN}Grafana is now accessible at:${NC} ${BLUE}http://localhost:3000${NC}\n"
echo "================================================================================"
echo ""
printf "  ${YELLOW}📊 GreenScale Dashboards:${NC}\n"
echo "     - GreenScale Energy Management Dashboard"
echo "     - Kubernetes Cluster Dashboard"
echo ""
printf "  ${YELLOW}🛑 To stop port-forwarding:${NC}\n"
echo "     kill $PF_PID"
echo ""
printf "  ${YELLOW}💡 Tip:${NC} Port-forward is running in the background\n"
echo "     Press Ctrl+C to exit this script (port-forward will continue)"
echo ""
echo "================================================================================"
echo ""

# Keep script running to show it's active (optional)
echo "Press Ctrl+C to exit (port-forward will continue in background)..."
echo ""

# Trap to provide clean exit message
trap 'echo ""; echo "ℹ️  Script exited. Port-forward still running (PID: $PF_PID)"; echo "   To stop: kill $PF_PID"; echo ""; exit 0' INT

# Keep running
wait
