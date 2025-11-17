#!/bin/bash

# GreenScale HVAC Zone Initialization Script
# Initializes HVAC zone thermal configurations in etcd for sustainability signals

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ETCD_ENDPOINTS="${ETCD_ENDPOINTS:-localhost:2379}"

echo "=================================================="
echo "GreenScale HVAC Zone Initialization"
echo "=================================================="
echo ""
echo "etcd endpoints: $ETCD_ENDPOINTS"
echo ""

# Check if curl is available
if ! command -v curl &> /dev/null; then
    echo "ERROR: curl is not installed"
    exit 1
fi

# Check if jq is available
if ! command -v jq &> /dev/null; then
    echo "ERROR: jq is not installed"
    echo "Install with: sudo apt install jq (Ubuntu) or brew install jq (macOS)"
    exit 1
fi

echo "Checking etcd availability..."
echo ""

# Wait for etcd to be available (with timeout)
MAX_RETRIES=30
RETRY_COUNT=0

while [ $RETRY_COUNT -lt $MAX_RETRIES ]; do
    if curl -s -f "http://${ETCD_ENDPOINTS}/health" > /dev/null 2>&1; then
        echo "✓ etcd is available"
        break
    fi

    RETRY_COUNT=$((RETRY_COUNT + 1))
    echo "Waiting for etcd... (attempt $RETRY_COUNT/$MAX_RETRIES)"
    sleep 2
done

if [ $RETRY_COUNT -eq $MAX_RETRIES ]; then
    echo "ERROR: etcd is not available at $ETCD_ENDPOINTS"
    echo ""
    echo "Make sure etcd is running:"
    echo "  Option 1 (k8s): kubectl --kubeconfig k3s-kubeconfig.yaml -n datastore port-forward svc/etcd 2379:2379"
    echo "  Option 2 (local): docker run -d -p 2379:2379 quay.io/coreos/etcd:latest"
    exit 1
fi

echo ""
echo "Initializing HVAC zones in etcd..."
echo "------------------------------------------------------"

# Function to create HVAC zone configuration in etcd
create_hvac_zone() {
    local zone_id=$1
    local base_temp=$2
    local base_humidity=$3
    local energy_kwh=$4
    local temp_variance=$5
    local humidity_variance=$6
    local description=$7

    echo ""
    echo "Creating HVAC zone: $zone_id"
    echo "  Description:     $description"
    echo "  Base temp:       ${base_temp}°C (±${temp_variance}°C)"
    echo "  Base humidity:   ${base_humidity}% (±${humidity_variance}%)"
    echo "  Energy:          ${energy_kwh} kWh"

    # Create JSON payload for zone configuration
    payload=$(jq -n \
        --arg zone_id "$zone_id" \
        --argjson base_temp "$base_temp" \
        --argjson base_humidity "$base_humidity" \
        --argjson energy "$energy_kwh" \
        --argjson temp_var "$temp_variance" \
        --argjson hum_var "$humidity_variance" \
        '{
            zone_id: $zone_id,
            base_temperature_c: $base_temp,
            base_humidity_percent: $base_humidity,
            energy_consumption_kwh: $energy,
            temperature_variance: $temp_var,
            humidity_variance: $hum_var
        }')

    # Encode payload for etcd v3 API (base64)
    encoded_value=$(echo -n "$payload" | base64 -w 0 2>/dev/null || echo -n "$payload" | base64)

    # Create etcd v3 PUT request
    etcd_request=$(jq -n \
        --arg key "/greenscale/hvac_zones/$zone_id" \
        --arg value "$encoded_value" \
        '{
            key: ($key | @base64),
            value: $value
        }')

    # Write to etcd using v3 API
    response=$(curl -s -X POST "http://${ETCD_ENDPOINTS}/v3/kv/put" \
        -H "Content-Type: application/json" \
        -d "$etcd_request")

    # Check if write was successful (etcd v3 returns empty object on success)
    if echo "$response" | jq -e 'has("header")' > /dev/null 2>&1; then
        echo "  ✓ Zone $zone_id created successfully"
    else
        echo "  ✗ Failed to create zone $zone_id"
        echo "  Response: $response"
        return 1
    fi
}

# HVAC Zone Configurations
# These match the node assignments in init-greenscale-nodes.sh
# Creating all zones in parallel for faster deployment

echo "Creating HVAC zones (parallel)..."

{
    # hvac-zone-1: Cool zone (optimal for consolidation)
    # Used by: k3s-master
    create_hvac_zone \
        "hvac-zone-1" \
        20.0 \
        45.0 \
        3.5 \
        1.5 \
        3.0 \
        "Cool zone - optimal for consolidation" &

    # hvac-zone-2: Medium zone (normal operation)
    # Used by: k3s-agent1
    create_hvac_zone \
        "hvac-zone-2" \
        22.0 \
        47.0 \
        4.2 \
        2.0 \
        4.0 \
        "Medium zone - normal operation" &

    # hvac-zone-3: Hot zone (should be evacuated during consolidation)
    # Used by: k3s-agent2
    create_hvac_zone \
        "hvac-zone-3" \
        26.0 \
        52.0 \
        6.8 \
        3.0 \
        6.0 \
        "Hot zone - prioritize evacuation" &

    # default: Fallback zone for unknown nodes
    create_hvac_zone \
        "default" \
        22.0 \
        45.0 \
        5.0 \
        2.0 \
        5.0 \
        "Default fallback zone" &

    # Wait for all zone creations to complete
    wait
}

echo ""
echo "=================================================="
echo "✓ HVAC zone initialization complete!"
echo "=================================================="
echo ""

# List created zones
echo "Verifying HVAC zones in etcd..."

# Query etcd for all zones
list_request=$(jq -n \
    --arg key "/greenscale/hvac_zones/" \
    '{
        key: ($key | @base64),
        range_end: ($key + "z" | @base64)
    }')

zones_response=$(curl -s -X POST "http://${ETCD_ENDPOINTS}/v3/kv/range" \
    -H "Content-Type: application/json" \
    -d "$list_request")

zone_count=$(echo "$zones_response" | jq -r '.count // 0')
echo "  Found $zone_count HVAC zones in etcd"

if [ "$zone_count" -gt 0 ]; then
    # Attempt to list zones, but don't fail if jq parsing has issues
    if ! echo "$zones_response" | jq -r '.kvs[]? |
        (.key | @base64d) as $decoded_key |
        (.value | @base64d) as $decoded_value |
        "  - \($decoded_key | split(\"/\")[-1]): \($decoded_value | fromjson | .base_temperature_c)°C"' 2>/dev/null; then
        echo "  (Could not parse zone details, but zones were created successfully)"
    fi
fi

echo ""
