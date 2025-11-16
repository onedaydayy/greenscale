#!/bin/bash
set -e

# Detect docker command (use .exe on Windows/WSL)
if command -v docker.exe &> /dev/null; then
    DOCKER_CMD="docker.exe"
elif command -v docker &> /dev/null; then
    DOCKER_CMD="docker"
else
    echo "ERROR: docker not found"
    exit 1
fi

echo "═══════════════════════════════════════════════════════════════"
echo "  🏗️  STEP 1: Build Predictive Scaling Engine"
echo "═══════════════════════════════════════════════════════════════"
echo ""

# Check if we're in the right directory
if [ ! -f "serve.py" ]; then
    echo "❌ Error: Must run from predictive_scaling_engine directory"
    echo "   Current directory: $(pwd)"
    echo "   Expected files: serve.py, train_mock.py, Dockerfile"
    exit 1
fi

echo "📍 Working directory: $(pwd)"
echo ""

# Step 1.1: Generate ML model
echo "───────────────────────────────────────────────────────────────"
echo "  Step 1.1: Generate ML Model"
echo "───────────────────────────────────────────────────────────────"

if [ ! -f "model.pkl" ]; then
    echo "⚠️  model.pkl not found. Generating initial model..."
    echo ""
    python train_mock.py
    
    if [ $? -ne 0 ]; then
        echo ""
        echo "❌ Failed to generate model"
        exit 1
    fi
    
    echo ""
    echo "✅ Model generated successfully"
    ls -lh model.pkl
else
    echo "✅ model.pkl already exists"
    ls -lh model.pkl
fi

echo ""

# Step 1.2: Build Docker image
echo "───────────────────────────────────────────────────────────────"
echo "  Step 1.2: Build Docker Image"
echo "───────────────────────────────────────────────────────────────"

IMAGE_NAME="greenscale/predictive-scaling-engine"
IMAGE_TAG="${1:-dev}"

echo "📦 Building image: ${IMAGE_NAME}:${IMAGE_TAG}"
echo ""

$DOCKER_CMD build -t ${IMAGE_NAME}:${IMAGE_TAG} .

if [ $? -eq 0 ]; then
    echo ""
    echo "═══════════════════════════════════════════════════════════════"
    echo "  ✅ BUILD COMPLETE!"
    echo "═══════════════════════════════════════════════════════════════"
    echo ""
    echo "📦 Image: ${IMAGE_NAME}:${IMAGE_TAG}"
    $DOCKER_CMD images | grep predictive-scaling-engine | head -1
    echo ""
    echo "📋 Next: Run deploy.sh to deploy to Kubernetes"
    echo "   ./scripts/deploy.sh"
    echo ""
else
    echo ""
    echo "❌ Build failed"
    exit 1
fi