#!/bin/bash
set -e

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
if ! docker images | grep -q "greenscale/predictive-scaling-engine.*dev"; then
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
kind load docker-image greenscale/predictive-scaling-engine:dev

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
kubectl apply -f ../../deploy/k8s/predictive-engine-rbac.yaml

echo "  2/4 Applying main deployment..."
kubectl apply -f ../../deploy/k8s/k8s-greenscale.yaml

echo "  3/4 Applying CronJob..."
kubectl apply -f ../../deploy/k8s/predictive-engine-cronjob.yaml 2>/dev/null || echo "  ⚠️  CronJob apply failed (may not exist yet)"

echo ""
echo "✅ Manifests applied"
echo ""

# Step 2.3: Wait for deployment
echo "───────────────────────────────────────────────────────────────"
echo "  Step 2.3: Wait for Deployment"
echo "───────────────────────────────────────────────────────────────"

echo "⏳ Waiting for pod to be ready (timeout: 120s)..."
kubectl wait --for=condition=available --timeout=120s deployment/predictive-scaling-engine -n greenscale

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
kubectl get pods -n greenscale -l app=predictive-scaling-engine
echo ""
echo "📊 Service Status:"
kubectl get svc -n greenscale predictive-scaling-engine
echo ""
echo "═══════════════════════════════════════════════════════════════"
echo "  📋 STEP 3: Testing (Run Manually)"
echo "═══════════════════════════════════════════════════════════════"
echo ""
echo "To test the deployment, run these commands:"
echo ""
echo "  # Terminal 1: Port forward"
echo "  kubectl port-forward -n greenscale svc/predictive-scaling-engine 50054:50054"
echo ""
echo "  # Terminal 2: Run tests"
echo "  python test_predictive.py"
echo ""
echo "  # Or check logs:"
echo "  kubectl logs -n greenscale -l app=predictive-scaling-engine -f"
echo ""
echo "  # Or check metrics:"
echo "  kubectl port-forward -n greenscale svc/predictive-scaling-engine 9000:9000"
echo "  curl http://localhost:9000/metrics | grep predictive_scaling"
echo ""