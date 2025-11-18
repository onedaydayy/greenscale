#!/bin/bash
# GreenScale Control Panel - Setup Script
#
# PURPOSE:
#   Prepare the control panel for first-time use or after repo changes
#   - Compiles gRPC proto files
#   - Sets up Python virtual environment
#   - Installs dependencies
#
# USAGE:
#   ./setup.sh                    # Full setup
#   ./setup.sh --force            # Force rebuild everything
#
# REQUIREMENTS:
#   - Python 3.11+ installed
#

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

# Default options
FORCE_REBUILD=false

# Colors
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
RED='\033[0;31m'
NC='\033[0m'

# Parse arguments
while [[ $# -gt 0 ]]; do
  case $1 in
    --force)
      FORCE_REBUILD=true
      shift
      ;;
    --help|-h)
      echo "Usage: $0 [options]"
      echo ""
      echo "Options:"
      echo "  --force          Force rebuild all components"
      echo "  --help, -h       Show this help message"
      exit 0
      ;;
    *)
      echo -e "${RED}Unknown option: $1${NC}"
      exit 1
      ;;
  esac
done

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}GreenScale Control Panel - Setup${NC}"
echo -e "${BLUE}========================================${NC}"
echo ""

# Step 1: Create virtual environment
echo -e "${YELLOW}[1/3] Setting up Python virtual environment...${NC}"

cd "$SCRIPT_DIR"

if [ ! -d "venv" ]; then
    echo -e "${YELLOW}  Creating virtual environment...${NC}"
    python3 -m venv venv
    echo -e "${GREEN}✓ Virtual environment created${NC}"
else
    echo -e "${GREEN}✓ Virtual environment exists${NC}"
fi

echo ""

# Step 2: Compile gRPC proto files
echo -e "${YELLOW}[2/3] Compiling gRPC proto files...${NC}"

# Activate venv and install grpcio-tools
source venv/bin/activate
pip install -q grpcio-tools grpcio protobuf

# Compile consolidation_engine proto
PROTO_DIR="$PROJECT_ROOT/pkg/consolidation_engine"
PROTO_FILE="$PROTO_DIR/consolidation_engine.proto"

if [ ! -f "$PROTO_FILE" ]; then
    echo -e "${RED}ERROR: Proto file not found: $PROTO_FILE${NC}"
    exit 1
fi

echo -e "${YELLOW}  Compiling consolidation_engine.proto...${NC}"
cd "$PROTO_DIR"

# Remove old compiled files if force rebuild
if [ "$FORCE_REBUILD" = true ]; then
    rm -f consolidation_engine_pb2.py consolidation_engine_pb2_grpc.py
fi

# Compile proto files
if python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. consolidation_engine.proto 2>/dev/null; then
    echo -e "${GREEN}✓ Proto files compiled successfully${NC}"
else
    echo -e "${RED}ERROR: Failed to compile proto files${NC}"
    exit 1
fi

# Verify compiled files exist
if [ ! -f "consolidation_engine_pb2.py" ] || [ ! -f "consolidation_engine_pb2_grpc.py" ]; then
    echo -e "${RED}ERROR: Compiled proto files not found${NC}"
    exit 1
fi

echo ""

# Step 3: Install Python dependencies
echo -e "${YELLOW}[3/3] Installing Python dependencies...${NC}"

cd "$SCRIPT_DIR"
source venv/bin/activate

if [ "$FORCE_REBUILD" = true ]; then
    echo -e "${YELLOW}  Force reinstalling dependencies...${NC}"
    pip install -q --force-reinstall -r requirements.txt
else
    pip install -q -r requirements.txt
fi

echo -e "${GREEN}✓ Dependencies installed${NC}"
echo ""

echo -e "${BLUE}========================================${NC}"
echo -e "${GREEN}Setup Complete!${NC}"
echo -e "${BLUE}========================================${NC}"
echo ""
echo -e "${YELLOW}Summary:${NC}"
echo -e "  ${GREEN}✓${NC} Python virtual environment ready"
echo -e "  ${GREEN}✓${NC} gRPC proto files compiled"
echo -e "  ${GREEN}✓${NC} Python dependencies installed"
echo ""
echo -e "${YELLOW}Next steps:${NC}"
echo "  1. Start the control panel:"
echo "     ./run.sh"
echo ""
echo "  2. Access the dashboard:"
echo "     http://localhost:8200"
echo ""
echo -e "${YELLOW}Troubleshooting:${NC}"
echo "  - If proto compilation fails: ./setup.sh --force"
echo "  - View logs: Check run.sh output for errors"
echo ""
