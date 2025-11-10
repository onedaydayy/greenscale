#!/usr/bin/env python3
"""
CronJob-friendly retraining trigger for Kubernetes

This script is designed to run inside the predictive-scaling-engine container
where proto files are already in the Python path.
"""

import grpc
import sys
import os
from datetime import datetime

# Import proto files (they're in /app in the container)
import predictive_scaling_pb2
import predictive_scaling_pb2_grpc


def trigger_retrain(host='localhost', port=50054):
    """Trigger model retraining via gRPC"""
    
    print("=" * 70)
    print("  🔄 Predictive Scaling Engine - Automatic Retraining (CronJob)")
    print("=" * 70)
    print(f"\n📅 Time: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC")
    print(f"🔌 Connecting to {host}:{port}...")
    
    try:
        channel = grpc.insecure_channel(f'{host}:{port}')
        stub = predictive_scaling_pb2_grpc.PredictiveServiceStub(channel)
        
        print("✅ Connected successfully!")
        print("\n🚀 Triggering model retraining...")
        print("⏳ This may take 1-2 minutes...\n")
        
        request = predictive_scaling_pb2.RetrainRequest()
        response = stub.TriggerRetrain(request, timeout=300)  # 5 min timeout
        
        print("=" * 70)
        if response.success:
            print("✅ RETRAINING SUCCESSFUL")
            print("=" * 70)
            print(f"\n📊 Results:")
            print(f"   Message:        {response.message}")
            print(f"   Model Version:  {response.model_version}")
            print(f"   New Accuracy:   {response.new_accuracy:.1%}")
            print(f"\n✨ Model is now ready to serve predictions!")
            return 0
        else:
            print("❌ RETRAINING FAILED")
            print("=" * 70)
            print(f"\n⚠️  Error: {response.message}")
            print(f"   Model Version: {response.model_version} (unchanged)")
            return 1
            
    except grpc.RpcError as e:
        print(f"\n❌ gRPC Error: {e.code()}")
        print(f"   Details: {e.details()}")
        return 1
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return 1
    finally:
        print("=" * 70)


if __name__ == "__main__":
    # Get connection details from command line args or environment
    import argparse
    
    parser = argparse.ArgumentParser(description='Trigger model retraining')
    parser.add_argument('--host', default='localhost', help='Predictive engine host')
    parser.add_argument('--port', type=int, default=50054, help='Predictive engine port')
    
    args = parser.parse_args()
    
    print(f"\n🎯 Target: {args.host}:{args.port}\n")
    
    sys.exit(trigger_retrain(args.host, args.port))
