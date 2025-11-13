#!/bin/bash
set -e

# Detect kubectl command (use .exe on Windows/WSL)
if command -v kubectl.exe &> /dev/null; then
    KUBECTL_CMD="kubectl.exe"
elif command -v kubectl &> /dev/null; then
    KUBECTL_CMD="kubectl"
else
    echo "ERROR: kubectl not found"
    exit 1
fi

# Detect docker command (use .exe on Windows/WSL)
if command -v docker.exe &> /dev/null; then
    DOCKER_CMD="docker.exe"
elif command -v docker &> /dev/null; then
    DOCKER_CMD="docker"
else
    echo "ERROR: docker not found"
    exit 1
fi

# Detect kind command (use .exe on Windows/WSL)
if command -v kind.exe &> /dev/null; then
    KIND_CMD="kind.exe"
elif command -v kind &> /dev/null; then
    KIND_CMD="kind"
else
    echo "ERROR: kind not found"
    exit 1
fi

echo "═══════════════════════════════════════════════════════════════"
echo "  🚀 STEP 2: Deploy to Kubernetes"
echo "═══════════════════════════════════════════════════════════════"
echo ""

# Check if we're in the right directory
if [ ! -f "serve.py" ]; then
    echo "❌ Error: Must run from predictive_scaling_engine directory"
    echo "   Current directory: $(pwd)"
    exit 1
fi

echo "📍 Working directory: $(pwd)"
echo ""

# Check if image exists
if ! $DOCKER_CMD images | grep -q "greenscale/predictive-scaling-engine.*dev"; then
    echo "⚠️  Docker image not found. Building first..."
    echo ""
    ./scripts/build.sh dev
    echo ""
else
    echo "✅ Docker image found: greenscale/predictive-scaling-engine:dev"
    echo ""
fi

# Step 2.1: Load into KIND cluster
echo "───────────────────────────────────────────────────────────────"
echo "  Step 2.1: Load Image into Cluster"
echo "───────────────────────────────────────────────────────────────"

echo "📥 Loading image into KIND cluster..."
$KIND_CMD load docker-image greenscale/predictive-scaling-engine:dev

if [ $? -eq 0 ]; then
    echo "✅ Image loaded successfully"
else
    echo "❌ Failed to load image into cluster"
    exit 1
fi

echo ""

# Step 2.2: Apply Kubernetes manifests
echo "───────────────────────────────────────────────────────────────"
echo "  Step 2.2: Apply Kubernetes Manifests"
echo "───────────────────────────────────────────────────────────────"

echo "☸️  Applying manifests..."
echo ""

# Apply in correct order
echo "  1/4 Applying RBAC..."
$KUBECTL_CMD apply -f ../../deploy/k8s/predictive-engine-rbac.yaml

echo "  2/4 Applying main deployment..."
$KUBECTL_CMD apply -f ../../deploy/k8s/k8s-greenscale.yaml

echo "  3/4 Applying CronJob..."
$KUBECTL_CMD apply -f ../../deploy/k8s/predictive-engine-cronjob.yaml 2>/dev/null || echo "  ⚠️  CronJob apply failed (may not exist yet)"

echo ""
echo "✅ Manifests applied"
echo ""

# Step 2.3: Wait for deployment
echo "───────────────────────────────────────────────────────────────"
echo "  Step 2.3: Wait for Deployment"
echo "───────────────────────────────────────────────────────────────"

echo "⏳ Waiting for pod to be ready (timeout: 120s)..."
$KUBECTL_CMD wait --for=condition=available --timeout=120s deployment/predictive-scaling-engine -n greenscale

if [ $? -eq 0 ]; then
    echo "✅ Deployment is ready!"
else
    echo "⚠️  Deployment timeout - check pod status manually"
fi

echo ""

# Show final status
echo "═══════════════════════════════════════════════════════════════"
echo "  ✅ DEPLOYMENT COMPLETE!"
echo "═══════════════════════════════════════════════════════════════"
echo ""
echo "📊 Pod Status:"
$KUBECTL_CMD get pods -n greenscale -l app=predictive-scaling-engine
echo ""
echo "📊 Service Status:"
$KUBECTL_CMD get svc -n greenscale predictive-scaling-engine
echo ""
echo "═══════════════════════════════════════════════════════════════"
echo "  📋 STEP 3: Testing (Run Manually)"
echo "═══════════════════════════════════════════════════════════════"
echo ""
echo "To test the deployment, run these commands:"
echo ""
echo "  # Terminal 1: Port forward"
echo "  $KUBECTL_CMD port-forward -n greenscale svc/predictive-scaling-engine 50054:50054"
echo ""
echo "  # Terminal 2: Run tests"
echo "  python test_predictive.py"
echo ""
echo "  # Or check logs:"
echo "  $KUBECTL_CMD logs -n greenscale -l app=predictive-scaling-engine -f"
echo ""
echo "  # Or check metrics:"
echo "  $KUBECTL_CMD port-forward -n greenscale svc/predictive-scaling-engine 9000:9000"
echo "  curl http://localhost:9000/metrics | grep predictive_scaling"
echo ""