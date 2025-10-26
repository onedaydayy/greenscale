#!/usr/bin/env python3
"""Test client for ConsolidationEngine gRPC service."""

import grpc
import consolidation_engine_pb2 as pb2
import consolidation_engine_pb2_grpc as pb2_grpc


def test_consolidation(host="localhost", port=50052):
    """Test the TriggerConsolidation RPC."""
    channel = grpc.insecure_channel(f"{host}:{port}")
    stub = pb2_grpc.ConsolidationEngineStub(channel)
    
    print("Testing ConsolidationEngine...")
    
    # Test dry-run consolidation
    print("\n1. Testing dry-run consolidation:")
    request = pb2.ConsolidationRequest(dry_run=True)
    try:
        response = stub.TriggerConsolidation(request)
        print(f"   Success: {response.success}")
        print(f"   Message: {response.message}")
        print(f"   Affected nodes: {list(response.affected_nodes)}")
    except grpc.RpcError as e:
        print(f"   Error: {e.code()} - {e.details()}")
    
    # Test actual consolidation (still simulated in our case)
    print("\n2. Testing actual consolidation:")
    request = pb2.ConsolidationRequest(dry_run=False)
    try:
        response = stub.TriggerConsolidation(request)
        print(f"   Success: {response.success}")
        print(f"   Message: {response.message}")
        print(f"   Affected nodes: {list(response.affected_nodes)}")
    except grpc.RpcError as e:
        print(f"   Error: {e.code()} - {e.details()}")
    
    print("\nTest complete!")


if __name__ == "__main__":
    import sys
    
    host = sys.argv[1] if len(sys.argv) > 1 else "localhost"
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 50052
    
    test_consolidation(host, port)
