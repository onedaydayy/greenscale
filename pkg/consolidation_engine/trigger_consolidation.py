#!/usr/bin/env python3
"""Trigger GreenScale Consolidation Engine via gRPC."""

import grpc
import socket
import sys
import consolidation_engine_pb2 as ce_pb2
import consolidation_engine_pb2_grpc as ce_pb2_grpc

def check_port_open(host="localhost", port=50052, timeout=2):
    """Check if port is open before attempting gRPC connection."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        result = sock.connect_ex((host, port))
        sock.close()
        return result == 0
    except Exception as e:
        print(f"❌ Port check failed: {e}")
        return False

def trigger_consolidation(dry_run=False, timeout=60):
    """Trigger consolidation via gRPC."""
    
    print("=== GreenScale Consolidation Trigger ===")
    print(f"Mode: {'DRY RUN' if dry_run else 'LIVE EXECUTION'}")
    print(f"Timeout: {timeout}s")
    print("")
    
    # Step 1: Check if port is accessible
    print("[1/3] Checking connection to localhost:50052...")
    if not check_port_open():
        print("❌ Port 50052 is not accessible")
        print("")
        print("💡 Start port-forward in another terminal:")
        print("   kubectl port-forward -n greenscale svc/consolidation-engine 50052:50052")
        print("")
        print("💡 Verify Consolidation Engine is running:")
        print("   kubectl get pods -n greenscale -l app=consolidation-engine")
        return False
    
    print("✓ Port 50052 is open")
    print("")
    
    # Step 2: Establish gRPC connection
    print("[2/3] Connecting to Consolidation Engine...")
    try:
        channel = grpc.insecure_channel("localhost:50052")
        stub = ce_pb2_grpc.ConsolidationEngineStub(channel)
        print("✓ gRPC channel established")
        print("")
    except Exception as e:
        print(f"❌ Failed to create gRPC channel: {e}")
        return False
    
    # Step 3: Trigger consolidation
    print(f"[3/3] Triggering consolidation (dry_run={dry_run})...")
    print("")
    
    try:
        request = ce_pb2.ConsolidationRequest(dry_run=dry_run)
        response = stub.TriggerConsolidation(request, timeout=timeout)
        
        print("=== Consolidation Result ===")
        print(f"✓ Success: {response.success}")
        print(f"📝 Message: {response.message}")
        print("")
        
        if response.affected_nodes:
            print(f"🖥️  Affected nodes: {', '.join(response.affected_nodes)}")
            print("")
            print("✅ Consolidation completed successfully!")
            print("")
            print("💡 Next steps:")
            print("   1. Check Grafana dashboard for updated metrics:")
            print("      - consolidation_engine_energy_saved_kwh_total")
            print("      - consolidation_engine_nodes_powered_down_total")
            print("   2. Verify in Grafana at http://localhost:3000")
            print("   3. Check Consolidation Engine logs:")
            print("      kubectl logs -n greenscale -l app=consolidation-engine --tail=50")
        else:
            print("ℹ️  No nodes affected - no consolidation performed")
            print("")
            print("💡 Possible reasons:")
            print("   1. All nodes are optimally utilized")
            print("   2. Recent placement cooldown is active (10 min)")
            print("   3. All nodes host reserved namespaces (kube-system, greenscale, etc.)")
            print("   4. Utilization threshold not met (default: 30%)")
            print("")
            print("💡 Try:")
            print("   - Lower threshold: kubectl set env deployment/consolidation-engine -n greenscale LOW_UTILIZATION_THRESHOLD=0.50")
            print("   - Check logs: kubectl logs -n greenscale -l app=consolidation-engine --tail=50")
            print("   - Check workload: kubectl get deployment -n demo-app")
        
        return response.success
        
    except grpc.RpcError as e:
        print(f"❌ gRPC Error: {e.code()}")
        print(f"   Details: {e.details()}")
        print("")
        
        if e.code() == grpc.StatusCode.DEADLINE_EXCEEDED:
            print("💡 Consolidation is taking longer than {timeout}s timeout")
            print("   This might mean:")
            print("   - Port-forward connection dropped")
            print("   - Consolidation Engine is processing (check logs)")
            print("   - Increase timeout and retry")
        elif e.code() == grpc.StatusCode.UNAVAILABLE:
            print("💡 Service unavailable - check port-forward:")
            print("   kubectl port-forward -n greenscale svc/consolidation-engine 50052:50052")
        
        return False
        
    except Exception as e:
        print(f"❌ Unexpected error: {e}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    # Parse arguments
    dry_run = "--dry-run" in sys.argv
    success = trigger_consolidation(dry_run=dry_run)
    
    print("")
    print("=" * 50)
    sys.exit(0 if success else 1)
