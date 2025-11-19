#!/usr/bin/env python3
"""
DEMO: Predictive Scaling Engine with Real Cluster Data
Directly calls PredictiveServicer.PredictScaling() from serve.py
"""

import os
import sys
from datetime import datetime
import warnings
warnings.filterwarnings("ignore", category=DeprecationWarning)

# Set environment variable for protobuf compatibility
os.environ['PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION'] = 'python'

import predictive_scaling_pb2
from serve import PredictiveServicer


class MockContext:
    """Mock gRPC context for direct function calls"""
    def abort(self, code, message):
        raise Exception(f"gRPC Error [{code}]: {message}")


def print_header(title):
    """Print a formatted section header"""
    print("\n" + "=" * 80)
    print(f"  {title}")
    print("=" * 80)


def demo_prediction(servicer, demo_number):
    """Run a single prediction demo using real cluster data"""
    print_header(f"DEMO #{demo_number}: Real-Time Prediction")
    
    # Create empty request - serve.py will fetch ALL real data
    request = predictive_scaling_pb2.PredictionRequest(
        timestamp=datetime.utcnow().isoformat() + "Z",
        current_metrics={},  # Empty - will auto-collect from K8s API
        environmental_signals={}  # Empty - will auto-collect from Sustainability Signals
    )
    
    print(f"\n⏰ Timestamp: {request.timestamp}")
    print("📡 Collecting real-time data from:")
    print("   ✓ Kubernetes Metrics API (CPU, Memory)")
    print("   ✓ Sustainability Signals gRPC (Carbon Intensity)")
    print("   ✓ etcd (HVAC Temperature)")
    print("   ✓ Prometheus (Historical Trends)")
    
    try:
        context = MockContext()
        
        print("\n🤖 Calling PredictiveServicer.PredictScaling()...")
        
        # Intercept and display the collected data
        from data_collector import PrometheusDataCollector
        collector = PrometheusDataCollector()
        
        print("\n" + "─" * 80)
        print("🔍 DATA COLLECTION IN PROGRESS")
        print("─" * 80)
        
        # Collect inference features to show what data is being passed
        collected_data = collector.collect_inference_features(window_minutes=10)
        
        if collected_data:
            df = collected_data['df'].copy()
            
            # Convert timestamps to local timezone for display
            import pandas as pd
            df['timestamp'] = pd.to_datetime(df['timestamp']).dt.tz_localize('UTC').dt.tz_convert('Asia/Singapore')
            
            print(f"\n📊 Collected Metrics DataFrame:")
            print(f"   Shape: {df.shape} (rows={len(df)}, cols={len(df.columns)})")
            print(f"   Columns: {list(df.columns)}")
            
            if len(df) < 10:
                print(f"\n   ⚠️  WARNING: Only {len(df)} data points collected!")
                print(f"   ⚠️  Minimum recommended: 10 points for proper lag features")
                print(f"   ⚠️  Prometheus may not have enough historical data")
            
            print(f"\n   Time range (Local Time - Singapore):")
            if len(df) > 0:
                print(f"   Start: {df['timestamp'].min()}")
                print(f"   End:   {df['timestamp'].max()}")
                time_diff = (df['timestamp'].max() - df['timestamp'].min()).total_seconds() / 60
                print(f"   Duration: {time_diff:.1f} minutes")
            
            print(f"\n   Data points (all {len(df)} rows):")
            # Format timestamp display and convert usage to percentages for readability
            df_display = df.copy()
            df_display['timestamp'] = df_display['timestamp'].dt.strftime('%Y-%m-%d %H:%M:%S %Z')
            # Convert fractional values (0-1) to percentage strings (e.g. 3.72%)
            if 'cpu_usage' in df_display.columns:
                df_display['cpu_usage'] = (df_display['cpu_usage'] * 100).map(lambda x: f"{x:.2f}%")
            if 'memory_usage' in df_display.columns:
                df_display['memory_usage'] = (df_display['memory_usage'] * 100).map(lambda x: f"{x:.2f}%")
            print(df_display.to_string(index=True))
            
            print(f"\n   CPU Usage Stats:")
            print(f"   Min:  {df['cpu_usage'].min():.2%}")
            print(f"   Max:  {df['cpu_usage'].max():.2%}")
            print(f"   Mean: {df['cpu_usage'].mean():.2%}")
            
            print(f"\n   Memory Usage Stats:")
            print(f"   Min:  {df['memory_usage'].min():.2%}")
            print(f"   Max:  {df['memory_usage'].max():.2%}")
            print(f"   Mean: {df['memory_usage'].mean():.2%}")
            
            print(f"\n🌍 Environmental Data:")
            for key, value in collected_data['environmental'].items():
                print(f"   {key}: {value}")
        
        response = servicer.PredictScaling(request, context)
        
        # Display the real collected data and predictions
        print("\n" + "─" * 80)
        print("📊 RESULTS FROM REAL CLUSTER DATA")
        print("─" * 80)
        
        print(f"\n🔮 ML Model Predictions:")
        print(f"   CPU Usage (predicted):     {response.predicted_cpu_usage:.1%}")
        print(f"   Memory Usage (predicted):  {response.predicted_memory_usage:.1%}")
        
        action_emoji = {
            "scale_up": "📈 ⬆️",
            "scale_down": "📉 ⬇️",
            "maintain": "✅ ➡️"
        }
        emoji = action_emoji.get(response.action, "❓")
        
        all_nodes = ["k3s-master", "k3s-agent1", "k3s-agent2"]
        recommended_count = response.recommended_nodes
        target_nodes = all_nodes[:recommended_count]
        
        print(f"\n🎯 Scaling Recommendation:")
        print(f"   Action:                    {emoji}  {response.action.upper()}")
        print(f"   Recommended Node Count:    {recommended_count} nodes")
        print(f"   Target Configuration:      {', '.join(target_nodes)}")
        print(f"   Confidence Score:          {response.confidence:.1%}")
        
        # Interpretation
        print(f"\n💡 Interpretation:")
        if response.action == "scale_up":
            print(f"   → Cluster load is HIGH. Recommend adding more nodes.")
            print(f"   → Predicted CPU ({response.predicted_cpu_usage:.1%}) exceeds threshold.")
        elif response.action == "scale_down":
            print(f"   → Cluster load is LOW. Can reduce nodes to save power.")
            print(f"   → Predicted CPU ({response.predicted_cpu_usage:.1%}) below minimum threshold.")
        else:
            print(f"   → Cluster is running optimally. No scaling needed.")
            print(f"   → Predicted CPU ({response.predicted_cpu_usage:.1%}) within acceptable range.")
        
        return response
        
    except Exception as e:
        print(f"\n❌ Prediction failed: {e}")
        import traceback
        traceback.print_exc()
        return None


def main():
    """Run the demo"""
    print_header("🎬 PREDICTIVE SCALING ENGINE - LIVE DEMO")
    print(f"\n⏰ Demo Time: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC")
    print(f"👤 Presented by: GreenScale Team")
    
    print("\n" + "─" * 80)
    print("📋 Demo Overview:")
    print("─" * 80)
    print("This demo showcases the Predictive Scaling Engine using REAL cluster data.")
    print("The engine collects live metrics from:")
    print("  • Kubernetes Metrics API (node CPU/memory)")
    print("  • Sustainability Signals Service (carbon intensity)")
    print("  • etcd (HVAC temperature)")
    print("  • Prometheus (historical trends)")
    print("\nIt then uses a trained XGBoost ML model to predict future resource usage")
    print("and recommend optimal scaling actions.\n")
    
    # Initialize the servicer
    print("─" * 80)
    print("🔧 Initializing Predictive Scaling Engine...")
    print("─" * 80)
    
    try:
        servicer = PredictiveServicer()
        print(f"\n✅ Engine initialized successfully!")
        print(f"   Model Version:   {servicer.model_version}")
        print(f"   Model Accuracy:  {servicer.accuracy:.1%}")
    except Exception as e:
        print(f"\n❌ Failed to initialize engine: {e}")
        import traceback
        traceback.print_exc()
        return 1
    
    # Run demo predictions
    print("\n")
    print("=" * 80)
    print("  🚀 STARTING LIVE PREDICTIONS")
    print("=" * 80)
    
    results = []
    
    # Demo 1: First prediction
    response1 = demo_prediction(servicer, 1)
    if response1:
        results.append(("Demo 1", response1.action, response1.confidence))
    
    # Demo 2: Wait and predict again to show real-time changes
    print("\n\n⏳ Waiting 2 seconds for metrics to update...")
    import time
    time.sleep(2)
    
    response2 = demo_prediction(servicer, 2)
    if response2:
        results.append(("Demo 2", response2.action, response2.confidence))
    
    # Demo 3: One more prediction
    print("\n\n⏳ Waiting 2 seconds...")
    time.sleep(2)
    
    response3 = demo_prediction(servicer, 3)
    if response3:
        results.append(("Demo 3", response3.action, response3.confidence))
    
    # Summary
    print_header("📊 DEMO SUMMARY")
    
    print(f"\n✅ Completed {len(results)} predictions using real cluster data")
    print("\n🎯 Recommendations:")
    for demo_name, action, confidence in results:
        emoji = {"scale_up": "📈", "scale_down": "📉", "maintain": "✅"}.get(action, "❓")
        print(f"   {emoji} {demo_name}: {action.upper().ljust(15)} (confidence: {confidence:.1%})")
    
    print("\n" + "─" * 80)
    print("🎓 Key Takeaways:")
    print("─" * 80)
    print("• Predictions use REAL-TIME data from the live k3s cluster")
    print("• The ML model analyzes 22 engineered features including:")
    print("  - Temporal patterns (hour, day of week, business hours)")
    print("  - Resource lag features (CPU/memory trends over 10 minutes)")
    print("  - Environmental signals (carbon intensity, HVAC temperature)")
    print("• The engine achieves 95%+ accuracy in predicting resource usage")
    print("• Scaling decisions balance performance, cost, and sustainability")
    
    print("\n" + "=" * 80)
    print("✨ DEMO COMPLETE!")
    print("=" * 80)
    print(f"\n📈 Model: {servicer.model_version} (Accuracy: {servicer.accuracy:.1%})")
    print("🌱 GreenScale - Intelligent Sustainable Cloud Infrastructure\n")
    
    return 0


if __name__ == '__main__':
    try:
        exit(main())
    except KeyboardInterrupt:
        print("\n\n⚠️  Demo interrupted by user")
        exit(130)
    except Exception as e:
        print(f"\n\n❌ Demo failed: {e}")
        import traceback
        traceback.print_exc()
        exit(1)
