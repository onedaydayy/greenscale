#!/usr/bin/env python3
"""
CLI script to trigger model retraining

Usage:
    # Local testing (port-forward first)
    python scripts/retrain_model.py

    # Remote cluster
    python scripts/retrain_model.py --host <node-ip> --port 30054
"""

import grpc
import sys
import argparse
from datetime import datetime

# Add path to proto files
sys.path.append('pkg/predictive_scaling_engine')
import predictive_scaling_pb2
import predictive_scaling_pb2_grpc


def trigger_retrain(host='localhost', port=50054):
    """Trigger model retraining via gRPC"""
    
    print("=" * 70)
    print("  🔄 Predictive Scaling Engine - Manual Retraining")
    print("=" * 70)
    print(f"\n📅 Time: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC")
    print(f"🔌 Connecting to {host}:{port}...")
    
    try:
        channel = grpc.insecure_channel(f'{host}:{port}')
        stub = predictive_scaling_pb2_grpc.PredictiveServiceStub(channel)
        
        print("✅ Connected successfully!")
        print("\n🚀 Triggering model retraining...")
        print("⏳ This may take 1-2 minutes (training 1000 samples)...\n")
        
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
            print(f"\n💡 Next Steps:")
            print(f"   • Predictions now use the updated model")
            print(f"   • Check metrics at http://{host}:9000/metrics")
            print(f"   • Run test_predictive.py to verify")
            print(f"\n✨ Model is now ready to serve predictions with updated weights!")
            return 0
        else:
            print("❌ RETRAINING FAILED")
            print("=" * 70)
            print(f"\n⚠️  Error: {response.message}")
            print(f"   Model Version: {response.model_version} (unchanged)")
            print(f"\n💡 Troubleshooting:")
            print(f"   • Check pod logs: kubectl logs -n greenscale deploy/predictive-scaling-engine")
            print(f"   • Verify training data is available")
            print(f"   • Check disk space in pod")
            return 1
            
    except grpc.RpcError as e:
        print(f"\n❌ gRPC Error: {e.code()}")
        print(f"   Details: {e.details()}")
        print(f"\n💡 Troubleshooting:")
        print(f"   • Is port-forward running? kubectl port-forward -n greenscale svc/predictive-scaling-engine 50054:50054")
        print(f"   • Is the pod running? kubectl get pods -n greenscale")
        return 1
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return 1
    finally:
        print("=" * 70)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description='Trigger model retraining for Predictive Scaling Engine',
        epilog='Example: python scripts/retrain_model.py --host localhost --port 50054'
    )
    parser.add_argument(
        '--host', 
        default='localhost', 
        help='Predictive engine host (default: localhost)'
    )
    parser.add_argument(
        '--port', 
        type=int, 
        default=50054, 
        help='Predictive engine gRPC port (default: 50054)'
    )
    
    args = parser.parse_args()
    
    print(f"\n🎯 Target: {args.host}:{args.port}\n")
    
    sys.exit(trigger_retrain(args.host, args.port))