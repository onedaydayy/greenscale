#!/usr/bin/env python3
"""
Test script for Predictive Scaling Engine gRPC API
"""

import grpc
import predictive_scaling_pb2
import predictive_scaling_pb2_grpc
from datetime import datetime, timezone

def test_predict_scaling():
    """Test PredictScaling RPC"""
    print("=" * 60)
    print("Testing PredictScaling RPC")
    print("=" * 60)
    
    # Connect to service
    channel = grpc.insecure_channel('localhost:50054')
    stub = predictive_scaling_pb2_grpc.PredictiveServiceStub(channel)
    
    # Create request
    request = predictive_scaling_pb2.PredictionRequest(
        timestamp=datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
        current_metrics={
            "cpu_current": 0.6,
            "cpu_lag": 0.55,
            "mem_current": 0.5,
            "mem_lag": 0.48
        },
        environmental_signals={
            "carbon_intensity": 250.0,
            "temperature": 22.0,
            "current_nodes": 3
        }
    )
    
    try:
        # Make request
        response = stub.PredictScaling(request, timeout=10)
        
        print("✅ Prediction successful!\n")
        print(f"Predicted CPU Usage:    {response.predicted_cpu_usage:.3f}")
        print(f"Predicted Memory Usage: {response.predicted_memory_usage:.3f}")
        print(f"Recommended Nodes:      {response.recommended_nodes}")
        print(f"Action:                 {response.action}")
        print(f"Confidence:             {response.confidence:.3f}")
        
        print(f"\n📊 Cost Breakdown:")
        print(f"  Energy Cost:   {response.cost_analysis.energy_cost:.3f}")
        print(f"  Thermal Cost:  {response.cost_analysis.thermal_cost:.3f}")
        print(f"  Carbon Cost:   {response.cost_analysis.carbon_cost:.3f}")
        print(f"  Wake-up Cost:  {response.cost_analysis.wakeup_cost:.3f}")
        print(f"  Total Cost:    {response.cost_analysis.total_cost:.3f}")
        
        return True
        
    except grpc.RpcError as e:
        print(f"❌ RPC Error: {e.code()}: {e.details()}")
        return False
    except Exception as e:
        print(f"❌ Error: {e}")
        return False

def test_forecast_window():
    """Test GetForecastWindow RPC"""
    print("\n" + "=" * 60)
    print("Testing GetForecastWindow RPC")
    print("=" * 60)
    
    channel = grpc.insecure_channel('localhost:50054')
    stub = predictive_scaling_pb2_grpc.PredictiveServiceStub(channel)
    
    # Get 6-hour forecast
    now = datetime.now(timezone.utc)
    start_time = now.isoformat().replace('+00:00', 'Z')  
    end_time = now.replace(hour=(now.hour + 6) % 24).isoformat().replace('+00:00', 'Z')  # ← FIX HERE
    
    request = predictive_scaling_pb2.ForecastRequest(
        start_time=start_time,
        end_time=end_time,
        interval_minutes=60
    )
    
    try:
        response = stub.GetForecastWindow(request, timeout=10)
        
        print(f"✅ Forecast successful!\n")
        print(f"Model Version: {response.model_version}")
        print(f"Forecast Points: {len(response.forecast)}\n")
        
        print("📈 Next 6 Hours Forecast:")
        print("-" * 60)
        for i, point in enumerate(response.forecast[:6]):
            print(f"  {point.timestamp[:19]}")
            print(f"    CPU: {point.cpu_forecast:.3f}, Memory: {point.memory_forecast:.3f}")
            print(f"    Recommended Nodes: {point.recommended_nodes}")
        
        return True
        
    except grpc.RpcError as e:
        print(f"❌ RPC Error: {e.code()}: {e.details()}")
        return False
    except Exception as e:
        print(f"❌ Error: {e}")
        return False

def test_model_health():
    """Test GetModelHealth RPC"""
    print("\n" + "=" * 60)
    print("Testing GetModelHealth RPC")
    print("=" * 60)
    
    channel = grpc.insecure_channel('localhost:50054')
    stub = predictive_scaling_pb2_grpc.PredictiveServiceStub(channel)
    
    request = predictive_scaling_pb2.HealthRequest()
    
    try:
        response = stub.GetModelHealth(request, timeout=5)
        
        print("✅ Health check successful!\n")
        print(f"Model Version:       {response.model_version}")
        print(f"Current Accuracy:    {response.current_accuracy:.3f}")
        print(f"Last Trained:        {response.last_trained}")
        print(f"Predictions Served:  {response.predictions_served}")
        print(f"Avg Latency:         {response.avg_latency_ms:.2f} ms")
        
        return True
        
    except grpc.RpcError as e:
        print(f"❌ RPC Error: {e.code()}: {e.details()}")
        return False
    except Exception as e:
        print(f"❌ Error: {e}")
        return False

def main():
    """Run all tests"""
    print("\n🚀 Predictive Scaling Engine - gRPC Test Suite")
    print("=" * 60)
    print(f"Testing against: localhost:50054")
    print(f"Time: {datetime.now(timezone.utc).isoformat()}")
    print("=" * 60 + "\n")
    
    results = []
    
    # Test 1: PredictScaling
    results.append(("PredictScaling", test_predict_scaling()))
    
    # Test 2: GetForecastWindow
    results.append(("GetForecastWindow", test_forecast_window()))
    
    # Test 3: GetModelHealth
    results.append(("GetModelHealth", test_model_health()))
    
    # Summary
    print("\n" + "=" * 60)
    print("📊 Test Summary")
    print("=" * 60)
    
    passed = sum(1 for _, result in results if result)
    total = len(results)
    
    for test_name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"  {test_name:20s} {status}")
    
    print("-" * 60)
    print(f"  Total: {passed}/{total} tests passed")
    print("=" * 60 + "\n")
    
    return 0 if passed == total else 1

if __name__ == '__main__':
    exit(main())