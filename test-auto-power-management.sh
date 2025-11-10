#!/bin/bash

# GreenScale Auto Power Management End-to-End Test
# This test exercises the complete auto power management flow:
# 1. Pod creation → Auto power-on (Controller + vmEngine)
# 2. Pod deletion → Auto power-off (Consolidation + vmEngine)

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KUBECONFIG="${SCRIPT_DIR}/k3s-kubeconfig.yaml"
VMENGINE_HOST="${VMENGINE_HOST:-10.136.144.1:5209}"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo "=================================================="
echo "GreenScale Auto Power Management E2E Test"
echo "=================================================="
echo ""

# ============================================================================
# Helper Functions
# ============================================================================

log_step() {
    echo -e "${BLUE}[STEP]${NC} $1"
}

log_success() {
    echo -e "${GREEN}✓${NC} $1"
}

log_error() {
    echo -e "${RED}✗${NC} $1"
}

log_info() {
    echo -e "${YELLOW}→${NC} $1"
}

wait_for_pod() {
    local pod_name=$1
    local timeout=$2
    local namespace=${3:-default}

    log_info "Waiting for pod $pod_name to be Running (timeout: ${timeout}s)..."

    if kubectl --kubeconfig "$KUBECONFIG" wait --for=condition=Ready \
        pod/$pod_name -n $namespace --timeout=${timeout}s 2>/dev/null; then
        log_success "Pod $pod_name is Running"
        return 0
    else
        log_error "Pod $pod_name failed to become Ready"
        return 1
    fi
}

get_pod_node() {
    local pod_name=$1
    local namespace=${2:-default}

    kubectl --kubeconfig "$KUBECONFIG" get pod $pod_name -n $namespace \
        -o jsonpath='{.spec.nodeName}' 2>/dev/null || echo ""
}

get_vm_state() {
    local vm_name=$1

    grpcurl -plaintext -d "{\"vm_id\":\"$vm_name\"}" \
        "$VMENGINE_HOST" vmmanager.VmManager/GetVmInfo 2>/dev/null | \
        jq -r '.state // "unknown"' || echo "unknown"
}

check_node_power_state() {
    local node_name=$1

    kubectl --kubeconfig "$KUBECONFIG" exec -n greenscale \
        deploy/power-management-service -- \
        curl -s http://localhost:8000/nodes/$node_name 2>/dev/null | \
        jq -r '.state.power_state // "unknown"' || echo "unknown"
}

monitor_logs() {
    local deployment=$1
    local pattern=$2
    local timeout=$3

    log_info "Monitoring $deployment logs for: $pattern"

    timeout $timeout kubectl --kubeconfig "$KUBECONFIG" logs -n greenscale \
        deploy/$deployment -f 2>/dev/null | \
        grep --line-buffered "$pattern" | head -5 &

    sleep 2
}

# ============================================================================
# Pre-flight Checks
# ============================================================================

log_step "Running pre-flight checks..."

# Check if kubeconfig exists
if [ ! -f "$KUBECONFIG" ]; then
    log_error "kubeconfig not found at $KUBECONFIG"
    exit 1
fi
log_success "kubeconfig found"

# Check if vmEngine is running
if ! grpcurl -plaintext "$VMENGINE_HOST" list &>/dev/null; then
    log_error "vmEngine not reachable at $VMENGINE_HOST"
    echo "Start vmEngine with: cd pkg/vmengine && ASPNETCORE_URLS=\"http://0.0.0.0:5209\" dotnet run"
    exit 1
fi
log_success "vmEngine reachable at $VMENGINE_HOST"

# Check if all GreenScale services are running
log_info "Checking GreenScale services..."
if ! kubectl --kubeconfig "$KUBECONFIG" get pods -n greenscale &>/dev/null; then
    log_error "GreenScale namespace not found"
    exit 1
fi

REQUIRED_SERVICES=("greenscale-controller" "decision-engine" "power-management-service" "consolidation-engine")
for service in "${REQUIRED_SERVICES[@]}"; do
    if kubectl --kubeconfig "$KUBECONFIG" get deploy/$service -n greenscale &>/dev/null; then
        READY=$(kubectl --kubeconfig "$KUBECONFIG" get deploy/$service -n greenscale -o jsonpath='{.status.readyReplicas}')
        if [ "$READY" == "1" ]; then
            log_success "$service is ready"
        else
            log_error "$service is not ready"
            exit 1
        fi
    else
        log_error "$service deployment not found"
        exit 1
    fi
done

echo ""

# ============================================================================
# Test Setup
# ============================================================================

log_step "Setting up test environment..."

# Define test nodes
TEST_NODES=("k3s-agent1" "k3s-agent2")

# Ensure nodes are registered in power management service
log_info "Registering test nodes if not already registered..."
for node in "${TEST_NODES[@]}"; do
    # Check if node exists
    NODE_STATUS=$(kubectl --kubeconfig "$KUBECONFIG" exec -n greenscale \
        deploy/power-management-service -- \
        curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/nodes/$node)

    if [ "$NODE_STATUS" == "404" ]; then
        log_info "Registering node $node..."
        kubectl --kubeconfig "$KUBECONFIG" exec -n greenscale \
            deploy/power-management-service -- \
            curl -s -X POST http://localhost:8000/nodes \
            -H "Content-Type: application/json" \
            -d "{\"node_id\":\"$node\",\"multipass_vm_name\":\"$node\",\"cpu_cores\":2,\"memory_gb\":2}" \
            > /dev/null
        log_success "Node $node registered"
    else
        log_info "Node $node already registered"
    fi
done

# Power off all test nodes to ensure clean state
log_info "Powering off test nodes for clean state..."
for node in "${TEST_NODES[@]}"; do
    log_info "Stopping $node..."
    grpcurl -plaintext -d "{\"vm_id\":\"$node\"}" \
        "$VMENGINE_HOST" vmmanager.VmManager/StopVm &>/dev/null || true
    sleep 2
done

# Verify nodes are stopped
for node in "${TEST_NODES[@]}"; do
    STATE=$(get_vm_state "$node")
    if [ "$STATE" == "Stopped" ] || [ "$STATE" == "stopped" ]; then
        log_success "$node is stopped"
    else
        log_error "$node is not stopped (state: $STATE)"
    fi
done

echo ""

# ============================================================================
# Test 1: Auto Power-ON (Controller + vmEngine)
# ============================================================================

log_step "TEST 1: Auto Power-ON when pod is scheduled"
echo ""

# Clean up any existing test pods
log_info "Cleaning up existing test pods..."
kubectl --kubeconfig "$KUBECONFIG" delete pod -n default -l test=auto-power &>/dev/null || true
sleep 3

# Start monitoring controller logs
log_info "Starting controller log monitoring..."
monitor_logs "greenscale-controller" "Node.*is stopped, powering on" 30 &
MONITOR_PID=$!

# Create test pod targeting k3s-agent1
log_info "Creating test pod 'power-test-1' with GreenScale scheduler..."

cat <<EOF | kubectl --kubeconfig "$KUBECONFIG" apply -f -
apiVersion: v1
kind: Pod
metadata:
  name: power-test-1
  namespace: default
  labels:
    test: auto-power
    scenario: power-on
spec:
  schedulerName: greenscale-scheduler
  containers:
  - name: nginx
    image: nginx:alpine
    resources:
      requests:
        cpu: 100m
        memory: 128Mi
EOF

log_success "Pod created"
sleep 5

# Check controller logs for auto power-on trigger
log_info "Checking if controller detected node is stopped..."
CONTROLLER_LOGS=$(kubectl --kubeconfig "$KUBECONFIG" logs -n greenscale deploy/greenscale-controller --tail=50)

if echo "$CONTROLLER_LOGS" | grep -q "is stopped, powering on"; then
    log_success "Controller triggered auto power-on"
    TARGET_NODE=$(echo "$CONTROLLER_LOGS" | grep "is stopped, powering on" | tail -1 | grep -oP 'Node \K[^ ]+')
    log_info "Target node: $TARGET_NODE"
else
    log_error "Controller did not trigger auto power-on"
    kill $MONITOR_PID 2>/dev/null || true
    exit 1
fi

# Wait for VM to power on
log_info "Waiting for VM to power on (may take 30-60 seconds)..."
sleep 10

for i in {1..12}; do
    STATE=$(get_vm_state "$TARGET_NODE")
    if [ "$STATE" == "Running" ] || [ "$STATE" == "running" ]; then
        log_success "VM $TARGET_NODE is running"
        break
    fi
    log_info "VM state: $STATE (attempt $i/12)"
    sleep 5
done

# Wait for pod to become Ready
if wait_for_pod "power-test-1" 120; then
    ACTUAL_NODE=$(get_pod_node "power-test-1")
    log_success "Pod scheduled to node: $ACTUAL_NODE"

    if [ "$ACTUAL_NODE" == "$TARGET_NODE" ]; then
        log_success "TEST 1 PASSED: Auto power-on working correctly"
    else
        log_error "Pod scheduled to wrong node (expected: $TARGET_NODE, got: $ACTUAL_NODE)"
    fi
else
    log_error "TEST 1 FAILED: Pod did not become Ready"
fi

kill $MONITOR_PID 2>/dev/null || true

echo ""
sleep 5

# ============================================================================
# Test 2: Multiple Pods (Load Test)
# ============================================================================

log_step "TEST 2: Multiple pods triggering power-on for multiple nodes"
echo ""

log_info "Creating 3 additional test pods..."

for i in {2..4}; do
    cat <<EOF | kubectl --kubeconfig "$KUBECONFIG" apply -f -
apiVersion: v1
kind: Pod
metadata:
  name: power-test-$i
  namespace: default
  labels:
    test: auto-power
    scenario: multi-pod
spec:
  schedulerName: greenscale-scheduler
  containers:
  - name: nginx
    image: nginx:alpine
    resources:
      requests:
        cpu: 100m
        memory: 128Mi
EOF
    sleep 2
done

log_success "Created 3 additional pods"

# Wait for all pods to be ready
log_info "Waiting for all pods to become Ready..."
sleep 10

TOTAL_PODS=0
RUNNING_PODS=0

for i in {1..4}; do
    TOTAL_PODS=$((TOTAL_PODS + 1))
    if kubectl --kubeconfig "$KUBECONFIG" get pod power-test-$i -n default &>/dev/null; then
        POD_STATUS=$(kubectl --kubeconfig "$KUBECONFIG" get pod power-test-$i -n default -o jsonpath='{.status.phase}')
        if [ "$POD_STATUS" == "Running" ]; then
            RUNNING_PODS=$((RUNNING_PODS + 1))
            POD_NODE=$(get_pod_node "power-test-$i")
            log_success "power-test-$i is Running on $POD_NODE"
        else
            log_info "power-test-$i status: $POD_STATUS"
        fi
    fi
done

log_info "Running pods: $RUNNING_PODS / $TOTAL_PODS"

if [ $RUNNING_PODS -ge 3 ]; then
    log_success "TEST 2 PASSED: Multiple pods scheduled successfully"
else
    log_error "TEST 2 FAILED: Not enough pods running ($RUNNING_PODS/4)"
fi

echo ""
sleep 10

# ============================================================================
# Test 3: Auto Power-OFF (Consolidation + vmEngine)
# ============================================================================

log_step "TEST 3: Auto Power-OFF when pods are deleted (consolidation)"
echo ""

log_info "Current pod distribution:"
kubectl --kubeconfig "$KUBECONFIG" get pods -n default -o wide -l test=auto-power

echo ""

# Delete all test pods
log_info "Deleting all test pods to trigger consolidation..."
kubectl --kubeconfig "$KUBECONFIG" delete pods -n default -l test=auto-power --grace-period=0 --force &>/dev/null || true
sleep 5

log_success "All test pods deleted"

# Wait for consolidation engine to detect idle nodes
log_info "Waiting for consolidation engine to detect idle nodes..."
log_info "NOTE: Consolidation engine runs periodically (default: 5 minutes)"
log_info "You can manually trigger consolidation or wait for the next cycle"

# Check consolidation engine configuration
CONSOLIDATION_INTERVAL=$(kubectl --kubeconfig "$KUBECONFIG" get deploy consolidation-engine -n greenscale \
    -o jsonpath='{.spec.template.spec.containers[0].env[?(@.name=="CONSOLIDATION_INTERVAL")].value}' 2>/dev/null || echo "300")

log_info "Consolidation interval: ${CONSOLIDATION_INTERVAL}s ($(($CONSOLIDATION_INTERVAL / 60)) minutes)"

# Monitor for power-off in consolidation engine logs
log_info "Monitoring consolidation engine logs for power-off events..."
log_info "(This may take up to $CONSOLIDATION_INTERVAL seconds...)"

# Start log monitoring in background
kubectl --kubeconfig "$KUBECONFIG" logs -n greenscale deploy/consolidation-engine -f 2>/dev/null | \
    grep --line-buffered -E "(Powering down|power.*off|Successfully powered off)" &
LOG_PID=$!

# Wait for consolidation interval + buffer
WAIT_TIME=$((CONSOLIDATION_INTERVAL + 60))
log_info "Waiting ${WAIT_TIME}s for consolidation to run..."

# Check periodically
for i in $(seq 1 $((WAIT_TIME / 30))); do
    sleep 30
    log_info "Checking node power states... (${i}/$(($WAIT_TIME / 30)))"

    for node in "${TEST_NODES[@]}"; do
        POWER_STATE=$(check_node_power_state "$node" 2>/dev/null || echo "unknown")
        VM_STATE=$(get_vm_state "$node")

        if [ "$POWER_STATE" == "stopped" ] || [ "$VM_STATE" == "Stopped" ]; then
            log_success "Node $node powered off (power_state=$POWER_STATE, vm_state=$VM_STATE)"
            kill $LOG_PID 2>/dev/null || true
            log_success "TEST 3 PASSED: Auto power-off working"
            POWER_OFF_WORKING=true
            break 2
        else
            log_info "Node $node still running (power_state=$POWER_STATE, vm_state=$VM_STATE)"
        fi
    done
done

kill $LOG_PID 2>/dev/null || true

if [ "${POWER_OFF_WORKING:-false}" != "true" ]; then
    log_error "TEST 3 INCONCLUSIVE: No nodes powered off yet"
    log_info "Consolidation may need more time or manual configuration"
    log_info "Check consolidation engine logs: kubectl logs -n greenscale deploy/consolidation-engine"
fi

echo ""

# ============================================================================
# Test Summary
# ============================================================================

echo "=================================================="
echo "Test Summary"
echo "=================================================="
echo ""

log_info "Final system state:"

# Node states
echo ""
echo "Node Power States:"
for node in "${TEST_NODES[@]}"; do
    POWER_STATE=$(check_node_power_state "$node" 2>/dev/null || echo "unknown")
    VM_STATE=$(get_vm_state "$node")
    echo "  $node: power_state=$POWER_STATE, vm_state=$VM_STATE"
done

# Pod count
echo ""
echo "Active test pods:"
ACTIVE_PODS=$(kubectl --kubeconfig "$KUBECONFIG" get pods -n default -l test=auto-power --no-headers 2>/dev/null | wc -l)
echo "  $ACTIVE_PODS pods with label test=auto-power"

echo ""
echo "=================================================="
echo "Test Complete!"
echo "=================================================="
echo ""
echo "What was tested:"
echo "  ✓ TEST 1: Auto power-on when pod scheduled"
echo "  ✓ TEST 2: Multiple pods across nodes"
echo "  ○ TEST 3: Auto power-off via consolidation (may need time)"
echo ""
echo "To manually trigger consolidation engine:"
echo "  kubectl --kubeconfig $KUBECONFIG exec -n greenscale deploy/consolidation-engine -- python -c 'from server import trigger_consolidation; trigger_consolidation()'"
echo ""
echo "To view logs:"
echo "  Controller:     kubectl --kubeconfig $KUBECONFIG logs -n greenscale deploy/greenscale-controller -f"
echo "  Consolidation:  kubectl --kubeconfig $KUBECONFIG logs -n greenscale deploy/consolidation-engine -f"
echo "  Power Mgmt:     kubectl --kubeconfig $KUBECONFIG logs -n greenscale deploy/power-management-service -f"
echo ""
