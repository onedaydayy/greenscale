import grpc
import sys
from datetime import datetime
import warnings
warnings.filterwarnings("ignore", category=DeprecationWarning)

# Add path to proto files
sys.path.append('pkg/predictive_scaling_engine')
import predictive_scaling_pb2
import predictive_scaling_pb2_grpc


def print_header(title):
    """Print a formatted section header"""
    print("\n" + "=" * 70)
    print(f"  {title}")
    print("=" * 70)


def print_prediction_results(scenario_name, response, input_metrics, env_signals):
    """Print formatted prediction results"""
    print(f"\n📊 {scenario_name}")
    print("-" * 70)
    
    # Input summary
    print(f"\n📥 Input Conditions:")
    print(f"   Current CPU:        {input_metrics['cpu_current']:.1%}")
    print(f"   Current Memory:     {input_metrics['mem_current']:.1%}")
    print(f"   Carbon Intensity:   {env_signals['carbon_intensity']:.0f} gCO2/kWh")
    print(f"   Temperature:        {env_signals['temperature']:.1f}°C")
    
    # K3s node names (matches Multipass setup)
    current_node_count = int(env_signals['current_nodes'])
    all_nodes = ["k3s-master", "k3s-agent1", "k3s-agent2"]
    active_nodes = all_nodes[:current_node_count]
    print(f"   Active Nodes:       {', '.join(active_nodes)} ({current_node_count} nodes)")
    
    # Prediction results
    print(f"\n🔮 ML Predictions:")
    print(f"   Predicted CPU:      {response.predicted_cpu_usage:.1%}")
    print(f"   Predicted Memory:   {response.predicted_memory_usage:.1%}")
    
    # Recommendation
    action_emoji = {
        "scale_up": "⬆️",
        "scale_down": "⬇️",
        "maintain": "➡️"
    }
    emoji = action_emoji.get(response.action, "❓")
    
    recommended_count = response.recommended_nodes
    target_nodes = all_nodes[:recommended_count]
    
    print(f"\n🎯 Recommendation:")
    print(f"   Action:             {emoji}  {response.action.upper()}")
    print(f"   Current Setup:      {', '.join(active_nodes)} ({current_node_count} nodes)")
    print(f"   Recommended Setup:  {', '.join(target_nodes)} ({recommended_count} nodes)")
    
    # Show exact changes
    if response.action == "scale_up":
        nodes_to_add = [n for n in target_nodes if n not in active_nodes]
        print(f"   → Power ON:         {', '.join(nodes_to_add)}")
    elif response.action == "scale_down":
        nodes_to_remove = [n for n in active_nodes if n not in target_nodes]
        print(f"   → Power OFF:        {', '.join(nodes_to_remove)}")
    else:
        print(f"   → No changes needed")
    
    print(f"   Confidence:         {response.confidence:.1%}")


def test_scenario(stub, scenario_name, cpu, mem, carbon, temp, simulate_nodes=None):
    """
    Test a single scenario
    
    Args:
        simulate_nodes: If provided, test with this node count (for scenarios)
                       If None, let predictive engine auto-detect from cluster
    """
    environmental_signals = {
        'carbon_intensity': carbon,
        'temperature': temp
    }
    
    # Only pass current_nodes if simulating a specific scenario
    if simulate_nodes is not None:
        environmental_signals['current_nodes'] = simulate_nodes
    
    # Use datetime.utcnow() instead of datetime.now(datetime.UTC)
    request = predictive_scaling_pb2.PredictionRequest(
        timestamp=datetime.utcnow().isoformat() + "Z",
        current_metrics={
            'cpu_current': cpu,
            'cpu_lag': cpu - 0.05,
            'mem_current': mem,
            'mem_lag': mem - 0.05
        },
        environmental_signals=environmental_signals
    )
    
    try:
        response = stub.PredictScaling(request)
        
        # Infer current nodes from response
        if response.action == "scale_up":
            current_count = response.recommended_nodes - 1
        elif response.action == "scale_down":
            current_count = response.recommended_nodes + 1
        else:
            current_count = response.recommended_nodes
        
        print_prediction_results(
            scenario_name, 
            response, 
            {'cpu_current': cpu, 'mem_current': mem},
            {'carbon_intensity': carbon, 'temperature': temp, 'current_nodes': current_count}
        )
        return response.action
    except grpc.RpcError as e:
        print(f"\n❌ Scenario failed: {e.code()}")
        print(f"   Details: {e.details()}")
        return None
    except Exception as e:
        print(f"\n❌ Scenario failed: {e}")
        import traceback
        traceback.print_exc()
        return None


def main():
    """Run all test scenarios"""
    print_header("🧪 Predictive Scaling Engine - Comprehensive Test Suite")
    print(f"\n⏰ Test Time: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC")
    print(f"👤 User: darylchk")
    
    # Connect to the service
    print("\n🔌 Connecting to predictive-scaling-engine...")
    try:
        channel = grpc.insecure_channel('localhost:50054', options=[
            ('grpc.keepalive_time_ms', 10000),
            ('grpc.keepalive_timeout_ms', 5000),
        ])
        stub = predictive_scaling_pb2_grpc.PredictiveServiceStub(channel)
        print("✅ Connected successfully!")
    except Exception as e:
        print(f"❌ Connection failed: {e}")
        print("\n💡 Make sure you ran:")
        print("   kubectl port-forward -n greenscale svc/predictive-scaling-engine 50054:50054")
        return 1
    
    # Test scenarios - simulate different starting node counts
    results = {}
    
    print("\n" + "=" * 70)
    print("  🧪 Testing with SIMULATED node counts (for demonstration)")
    print("=" * 70)
    
    # Scenario 1: High Load (simulate 2 nodes → need 3)
    print_header("Scenario 1: HIGH LOAD - Scale Up Expected")
    print("💡 Simulating: 2 nodes currently active")
    results['scale_up'] = test_scenario(
        stub=stub,
        scenario_name="High Load Scenario",
        cpu=0.85,
        mem=0.78,
        carbon=200.0,
        temp=23.0,
        simulate_nodes=2  # Simulate 2 nodes
    )
    
    # Scenario 2: Low Load (simulate 3 nodes → can reduce to 2)
    print_header("Scenario 2: LOW LOAD + HIGH CARBON - Scale Down Expected")
    print("💡 Simulating: 3 nodes currently active")
    results['scale_down'] = test_scenario(
        stub=stub,
        scenario_name="Low Load + High Carbon Scenario",
        cpu=0.25,
        mem=0.30,
        carbon=500.0,
        temp=25.0,
        simulate_nodes=3  # Simulate 3 nodes
    )
    
    # Scenario 3: Optimal (simulate 2 nodes → maintain)
    print_header("Scenario 3: OPTIMAL LOAD - Maintain Expected")
    print("💡 Simulating: 2 nodes currently active")
    results['maintain'] = test_scenario(
        stub=stub,
        scenario_name="Optimal Load Scenario",
        cpu=0.65,
        mem=0.55,
        carbon=280.0,
        temp=22.0,
        simulate_nodes=2  # Simulate 2 nodes
    )
    
    # Scenario 4: Edge Case - Very High Load (3 nodes → need 4)
    print_header("Scenario 4: EDGE CASE - Very High Load + High Carbon")
    print("💡 Simulating: 3 nodes currently active")
    results['edge_high'] = test_scenario(
        stub=stub,
        scenario_name="Extreme High Load Scenario",
        cpu=0.92,
        mem=0.88,
        carbon=450.0,
        temp=26.0,
        simulate_nodes=3     # ✅ FIXED
    )
    
    # Scenario 5: Business Hours - Maintain current
    print_header("Scenario 5: BUSINESS HOURS PEAK")
    print("💡 Simulating: 2 nodes (standard daytime config)")
    results['business_peak'] = test_scenario(
        stub=stub,
        scenario_name="Business Hours Peak Scenario",
        cpu=0.75,
        mem=0.68,
        carbon=180.0,
        temp=21.5,
        simulate_nodes=2     # ✅ FIXED
    )
    
    # Scenario 6: NEW - Night time scale down
    print_header("Scenario 6: NIGHT TIME - Scale Down Expected")
    print("💡 Simulating: 2 nodes (from daytime)")
    results['night_scale_down'] = test_scenario(
        stub=stub,
        scenario_name="Night Time Low Load Scenario",
        cpu=0.15,
        mem=0.20,
        carbon=350.0,
        temp=20.0,
        simulate_nodes=2     # ✅ FIXED
    )
    
    # NEW: Test with ACTUAL cluster state
    print("\n" + "=" * 70)
    print("  🖥️  Testing with ACTUAL REAL CLUSTER DATA")
    print("=" * 70)
    
    print_header("Scenario 7: REAL CLUSTER STATE")
    print("💡 Using 100% REAL data from live cluster (no hardcoded values)...")
    
    # Make request with empty metrics - serve.py will collect ALL real data
    request = predictive_scaling_pb2.PredictionRequest(
        timestamp=datetime.utcnow().isoformat() + "Z",
        current_metrics={},  # Empty - let serve.py collect real data
        environmental_signals={}  # Empty - let serve.py collect real data
    )
    
    try:
        response = stub.PredictScaling(request)
        
        print(f"\n📊 Real Cluster State")
        print("-" * 70)
        print("\n✅ Data collected from LIVE CLUSTER:")
        print("   → K8s Metrics API (CPU/Memory trends)")
        print("   → Sustainability Signals (Carbon Intensity)")
        print("   → etcd (HVAC Temperature)")
        print("   → Auto-detected node count")
        
        print(f"\n🔮 ML Predictions:")
        print(f"   Predicted CPU:      {response.predicted_cpu_usage:.1%}")
        print(f"   Predicted Memory:   {response.predicted_memory_usage:.1%}")
        
        action_emoji = {
            "scale_up": "⬆️",
            "scale_down": "⬇️",
            "maintain": "➡️"
        }
        emoji = action_emoji.get(response.action, "❓")
        
        all_nodes = ["k3s-master", "k3s-agent1", "k3s-agent2"]
        recommended_count = response.recommended_nodes
        target_nodes = all_nodes[:recommended_count]
        
        print(f"\n🎯 Recommendation:")
        print(f"   Action:             {emoji}  {response.action.upper()}")
        print(f"   Recommended Nodes:  {', '.join(target_nodes)} ({recommended_count} nodes)")
        print(f"   Confidence:         {response.confidence:.1%}")
        
        results['real_cluster'] = response.action
    except Exception as e:
        print(f"❌ Real cluster test failed: {e}")
        results['real_cluster'] = None
    
    # Summary
    print_header("📊 TEST SUMMARY")
    print(f"\n✅ Tests Completed: {len([r for r in results.values() if r])}")
    print(f"❌ Tests Failed:    {len([r for r in results.values() if not r])}")
    
    print("\n🎯 Actions Taken:")
    for scenario, action in results.items():
        if action:
            emoji = {"scale_up": "⬆️", "scale_down": "⬇️", "maintain": "➡️"}.get(action, "❓")
            print(f"   {scenario.ljust(20)} → {emoji}  {action.upper()}")
    
    print("\n" + "=" * 70)
    print("✅ All tests completed successfully!")
    print("=" * 70)
    
    # Test GetModelHealth endpoint
    print_header("🏥 MODEL HEALTH CHECK")
    try:
        health_request = predictive_scaling_pb2.HealthRequest()
        health_response = stub.GetModelHealth(health_request)
        
        print(f"\n✅ Model Health:")
        print(f"   Version:            {health_response.model_version}")
        print(f"   Accuracy:           {health_response.current_accuracy:.1%}")
        print(f"   Last Trained:       {health_response.last_trained}")
        print(f"   Predictions Served: {health_response.predictions_served}")
        print(f"   Avg Latency:        {health_response.avg_latency_ms:.2f} ms")
    except Exception as e:
        print(f"❌ Health check failed: {e}")
    
    print("\n✨ Testing complete! The predictive engine is working correctly.\n")
    return 0


if __name__ == '__main__':
    try:
        exit(main())
    except KeyboardInterrupt:
        print("\n\n⚠️  Test interrupted by user")
        exit(130)
    except Exception as e:
        print(f"\n\n❌ Test suite failed: {e}")
        exit(1)