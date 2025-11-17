#!/bin/bash

# Run vmEngine on Host (NOT in container)
# vmEngine needs direct access to Multipass, so it runs natively on the host

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VMENGINE_DIR="$SCRIPT_DIR/pkg/vmengine"

# Colors
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m'

echo "=================================================="
echo "GreenScale vmEngine Host Runner"
echo "=================================================="
echo ""

# Check if .NET is installed
if ! command -v dotnet &> /dev/null; then
    echo -e "${RED}✗${NC} .NET SDK not found!"
    echo ""
    echo "Install .NET 9.0 SDK:"
    echo "  https://dotnet.microsoft.com/download/dotnet/9.0"
    echo ""
    exit 1
fi
echo -e "${GREEN}✓${NC} .NET SDK is installed ($(dotnet --version))"

# Check if Multipass is installed
if ! command -v multipass &> /dev/null; then
    echo -e "${RED}✗${NC} Multipass not found!"
    echo ""
    echo "Install Multipass:"
    echo "  https://multipass.run/install"
    echo ""
    exit 1
fi
echo -e "${GREEN}✓${NC} Multipass is installed ($(multipass version | head -n1))"

# Check if vmEngine directory exists
if [ ! -d "$VMENGINE_DIR" ]; then
    echo -e "${RED}✗${NC} vmEngine directory not found: $VMENGINE_DIR"
    exit 1
fi
echo -e "${GREEN}✓${NC} vmEngine directory found"

# Check if vmEngine is already running
if command -v grpcurl &> /dev/null; then
    if grpcurl -plaintext localhost:5209 list &>/dev/null; then
        echo ""
        echo -e "${YELLOW}⚠${NC} vmEngine is already running on port 5209"
        echo ""
        echo "To restart:"
        echo "  1. Find and kill the existing process:"
        echo "     ps aux | grep vmengine"
        echo "     kill <PID>"
        echo "  2. Run this script again"
        echo ""
        exit 0
    fi
fi

echo ""
echo "=================================================="
echo "Starting vmEngine on Host"
echo "=================================================="
echo ""
echo -e "${BLUE}→${NC} Changing to vmEngine directory..."
cd "$VMENGINE_DIR"

echo -e "${BLUE}→${NC} Starting vmEngine with dotnet run..."
echo ""
echo "Listening on: http://0.0.0.0:5209"
echo "Press Ctrl+C to stop"
echo ""
echo "=================================================="
echo ""

# Set environment variable and run vmEngine
export ASPNETCORE_URLS="http://0.0.0.0:5209"
export ASPNETCORE_ENVIRONMENT="Production"

# Run vmEngine (this will block until Ctrl+C)
dotnet run URLS="http://0.0.0.0:5209"
