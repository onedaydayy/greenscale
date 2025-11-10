#!/bin/bash

# Run vmEngine in Docker container with Multipass access
# This script handles platform-specific Multipass socket mounting

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IMAGE_NAME="greenscale/vmengine:dev"
CONTAINER_NAME="greenscale-vmengine"

# Colors
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

echo "=================================================="
echo "GreenScale vmEngine Docker Runner"
echo "=================================================="
echo ""

# Detect platform
PLATFORM=$(uname -s)
echo -e "${YELLOW}→${NC} Detected platform: $PLATFORM"

# Check if Multipass is installed
if ! command -v multipass &> /dev/null; then
    echo -e "${RED}✗${NC} Multipass not found!"
    echo "Install Multipass: https://multipass.run/install"
    exit 1
fi
echo -e "${GREEN}✓${NC} Multipass is installed"

# Stop and remove existing container
if docker ps -a --format '{{.Names}}' | grep -q "^${CONTAINER_NAME}$"; then
    echo -e "${YELLOW}→${NC} Stopping existing container..."
    docker stop $CONTAINER_NAME 2>/dev/null || true
    docker rm $CONTAINER_NAME 2>/dev/null || true
fi

# Build image if it doesn't exist
if ! docker images --format '{{.Repository}}:{{.Tag}}' | grep -q "^${IMAGE_NAME}$"; then
    echo -e "${YELLOW}→${NC} Building vmEngine Docker image..."
    docker build -t $IMAGE_NAME "$SCRIPT_DIR/pkg/vmengine"
    echo -e "${GREEN}✓${NC} Image built"
else
    echo -e "${GREEN}✓${NC} Image exists: $IMAGE_NAME"
fi

# Determine Multipass socket location and Docker run args
case "$PLATFORM" in
    Linux*)
        # Linux with snap
        if [ -S "/var/snap/multipass/common/multipass_socket" ]; then
            MULTIPASS_SOCKET="/var/snap/multipass/common/multipass_socket"
            SOCKET_MOUNT="-v ${MULTIPASS_SOCKET}:${MULTIPASS_SOCKET}"
            echo -e "${GREEN}✓${NC} Found Multipass socket: $MULTIPASS_SOCKET"
        else
            echo -e "${RED}✗${NC} Multipass socket not found at /var/snap/multipass/common/multipass_socket"
            echo "Trying to detect alternative locations..."

            # Check for non-snap installations
            if [ -S "/var/run/multipass_socket" ]; then
                MULTIPASS_SOCKET="/var/run/multipass_socket"
                SOCKET_MOUNT="-v ${MULTIPASS_SOCKET}:${MULTIPASS_SOCKET}"
                echo -e "${GREEN}✓${NC} Found Multipass socket: $MULTIPASS_SOCKET"
            else
                echo -e "${RED}✗${NC} Could not find Multipass socket"
                echo "vmEngine will try to use Multipass CLI instead"
                SOCKET_MOUNT=""
            fi
        fi

        # Use host network on Linux for easy access from k3s
        NETWORK_MODE="--network host"
        ;;

    Darwin*)
        # macOS - Multipass uses different mechanisms
        echo -e "${YELLOW}⚠${NC} macOS detected: Multipass integration requires special setup"
        echo "On macOS, Multipass uses hyperkit/qemu and doesn't expose a socket"
        echo "vmEngine will use multipass CLI commands via Docker exec"
        SOCKET_MOUNT=""
        NETWORK_MODE="-p 5209:5209"
        ;;

    MINGW*|MSYS*|CYGWIN*)
        # Windows
        echo -e "${YELLOW}⚠${NC} Windows detected: Multipass integration requires special setup"
        echo "On Windows, vmEngine should communicate with Multipass via CLI"
        SOCKET_MOUNT=""
        NETWORK_MODE="-p 5209:5209"
        ;;

    *)
        echo -e "${RED}✗${NC} Unsupported platform: $PLATFORM"
        exit 1
        ;;
esac

echo ""
echo -e "${YELLOW}→${NC} Starting vmEngine container..."

# Run container
# shellcheck disable=SC2086
docker run -d \
    --name $CONTAINER_NAME \
    --restart unless-stopped \
    $NETWORK_MODE \
    $SOCKET_MOUNT \
    -e ASPNETCORE_URLS=http://+:5209 \
    -e ASPNETCORE_ENVIRONMENT=Production \
    $IMAGE_NAME

echo ""
echo -e "${GREEN}✓${NC} vmEngine container started"

# Wait for container to be healthy
echo -e "${YELLOW}→${NC} Waiting for vmEngine to be ready..."
sleep 3

# Check if grpcurl is available
if command -v grpcurl &> /dev/null; then
    # Get container IP (if not using host network)
    if [ "$PLATFORM" = "Linux" ]; then
        VMENGINE_ADDR="localhost:5209"
    else
        VMENGINE_ADDR="localhost:5209"
    fi

    if grpcurl -plaintext $VMENGINE_ADDR list &>/dev/null; then
        echo -e "${GREEN}✓${NC} vmEngine is responding"
        echo ""
        echo "Available services:"
        grpcurl -plaintext $VMENGINE_ADDR list
    else
        echo -e "${RED}✗${NC} vmEngine is not responding on $VMENGINE_ADDR"
        echo "Check logs with: docker logs $CONTAINER_NAME"
    fi
else
    echo -e "${YELLOW}⚠${NC} grpcurl not installed, skipping connectivity test"
    echo "Install with: go install github.com/fullstorydev/grpcurl/cmd/grpcurl@latest"
fi

echo ""
echo "=================================================="
echo "vmEngine Status"
echo "=================================================="
echo "Container name: $CONTAINER_NAME"
echo "Image: $IMAGE_NAME"
echo "Port: 5209"
echo ""
echo "Useful commands:"
echo "  View logs:    docker logs -f $CONTAINER_NAME"
echo "  Stop:         docker stop $CONTAINER_NAME"
echo "  Restart:      docker restart $CONTAINER_NAME"
echo "  Remove:       docker rm -f $CONTAINER_NAME"
echo ""
echo "Test connectivity:"
if [ "$PLATFORM" = "Linux" ]; then
    echo "  grpcurl -plaintext localhost:5209 list"
    echo "  curl http://localhost:5209"
    echo ""
    echo "From k3s pods, use gateway IP:"
    echo "  kubectl exec <pod> -- curl http://10.136.144.1:5209"
else
    echo "  grpcurl -plaintext localhost:5209 list"
    echo "  curl http://localhost:5209"
fi
echo ""
