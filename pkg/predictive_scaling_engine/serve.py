#!/usr/bin/env python3
"""
Predictive Scaling Engine gRPC Server
"""

import grpc
from concurrent import futures
import pickle
import logging
import os
import sys
import pandas as pd
from datetime import datetime, timedelta
from prometheus_client import start_http_server, Counter, Histogram, Gauge, Info

# Import generated protobuf code
import predictive_scaling_pb2
import predictive_scaling_pb2_grpc

# Import local modules
from models import HybridPredictiveModel
from cost_model import MultiCostOptimizer

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Prometheus metrics
RPC_REQUESTS = Counter('predictive_scaling_rpc_requests_total', 'Total RPC requests', ['method', 'status'])
RPC_LATENCY = Histogram('predictive_scaling_rpc_latency_seconds', 'RPC latency in seconds', ['method'])
MODEL_ACCURACY = Gauge('predictive_scaling_model_accuracy', 'Model R² accuracy score')
PREDICTIONS_SERVED = Counter('predictive_scaling_predictions_total', 'Total predictions served')
MODEL_INFO = Info('predictive_scaling_model', 'Model version and metadata')


class PredictiveServicer(predictive_scaling_pb2_grpc.PredictiveServiceServicer):
    """
    gRPC service implementation for Predictive Scaling
    """
    
    def __init__(self):
        self.model = None
        self.cost_optimizer = MultiCostOptimizer()
        self.model_version = "unknown"
        self.trained_at = "unknown"
        self.accuracy = 0.0
        
        self._load_model()
    
    def _load_model(self):
        """Load trained model from disk"""
        try:
            logger.info("Loading trained model...")
            
            if not os.path.exists('model.pkl'):
                logger.error("Model file not found! Please run train.py first.")
                raise FileNotFoundError("model.pkl not found")
            
            self.model = HybridPredictiveModel()
            self.model.load_model('model.pkl')
            
            self.model_version = self.model.model_version
            self.accuracy = self.model.accuracy_metrics.get('overall_r2', 0.0)
            
            MODEL_ACCURACY.set(self.accuracy)
            MODEL_INFO.info({
                'version': self.model_version,
                'accuracy': str(self.accuracy),
                'features': str(len(self.model.feature_names))
            })
            
            logger.info(f"Model loaded successfully (version: {self.model_version}, accuracy: {self.accuracy:.3f})")
            
        except Exception as e:
            logger.error(f"Failed to load model: {e}")
            raise
    
    def PredictScaling(self, request, context):
        """
        Predict optimal scaling action for given timestamp
        """
        method = 'PredictScaling'
        
        with RPC_LATENCY.labels(method=method).time():
            try:
                logger.info(f"Received PredictScaling request for timestamp: {request.timestamp}")
                
                # Parse timestamp
                ts = datetime.fromisoformat(request.timestamp.replace('Z', '+00:00'))
                
                # Extract current metrics
                cpu_current = request.current_metrics.get('cpu_current', 0.5)
                cpu_lag = request.current_metrics.get('cpu_lag', cpu_current)
                mem_current = request.current_metrics.get('mem_current', 0.5)
                mem_lag = request.current_metrics.get('mem_lag', mem_current)
                
                # Extract environmental signals
                carbon_intensity = request.environmental_signals.get('carbon_intensity', 300.0)
                temperature = request.environmental_signals.get('temperature', 22.0)
                current_nodes = int(request.environmental_signals.get('current_nodes', 3))
                
                # Prepare features for prediction
                features = pd.DataFrame([{
                    'hour': ts.hour,
                    'day_of_week': ts.weekday(),
                    'is_weekend': 1 if ts.weekday() >= 5 else 0,
                    'is_business_hours': 1 if 9 <= ts.hour <= 17 else 0,
                    'cpu_lag_1': cpu_current,
                    'cpu_lag_2': cpu_lag,
                    'cpu_lag_6': cpu_lag,
                    'cpu_lag_24': cpu_lag,
                    'mem_lag_1': mem_current,
                    'mem_lag_2': mem_lag,
                    'mem_lag_6': mem_lag,
                    'mem_lag_24': mem_lag,
                    'cpu_ma_10': cpu_current,
                    'cpu_std_10': 0.05,
                    'mem_ma_10': mem_current,
                    'mem_std_10': 0.05,
                }])
                
                # Make prediction
                cpu_pred, mem_pred = self.model.predict(features)
                
                logger.info(f"Predicted CPU: {cpu_pred:.3f}, Memory: {mem_pred:.3f}")
                
                # Calculate predicted load (sum of CPU predictions across nodes)
                predicted_load = cpu_pred * current_nodes
                
                # Optimize node count using cost model
                optimal_nodes, action, cost_breakdown = self.cost_optimizer.optimize_node_count(
                    predicted_load=predicted_load,
                    carbon_intensity=carbon_intensity,
                    predicted_temp=temperature,
                    current_nodes=current_nodes
                )
                
                logger.info(f"Optimal nodes: {optimal_nodes}, Action: {action}")
                
                # Create cost breakdown message
                cost_msg = predictive_scaling_pb2.CostBreakdown(
                    energy_cost=cost_breakdown['energy_cost'],
                    thermal_cost=cost_breakdown['thermal_cost'],
                    carbon_cost=cost_breakdown['carbon_cost'],
                    wakeup_cost=cost_breakdown['wakeup_cost'],
                    total_cost=cost_breakdown['total_cost']
                )
                
                # Create response
                response = predictive_scaling_pb2.PredictionResponse(
                    predicted_cpu_usage=cpu_pred,
                    predicted_memory_usage=mem_pred,
                    recommended_nodes=optimal_nodes,
                    action=action,
                    confidence=self.accuracy,
                    cost_analysis=cost_msg
                )
                
                PREDICTIONS_SERVED.inc()
                RPC_REQUESTS.labels(method=method, status='success').inc()
                
                return response
                
            except Exception as e:
                logger.error(f"PredictScaling failed: {e}", exc_info=True)
                RPC_REQUESTS.labels(method=method, status='error').inc()
                context.abort(grpc.StatusCode.INTERNAL, str(e))
    
    def GetForecastWindow(self, request, context):
        """
        Get forecast for a time window
        """
        method = 'GetForecastWindow'
        
        with RPC_LATENCY.labels(method=method).time():
            try:
                logger.info(f"Received GetForecastWindow request: {request.start_time} to {request.end_time}")
                
                start_time = datetime.fromisoformat(request.start_time.replace('Z', '+00:00'))
                end_time = datetime.fromisoformat(request.end_time.replace('Z', '+00:00'))
                interval_minutes = request.interval_minutes or 60
                
                # Generate forecast points
                forecast_points = []
                current_time = start_time
                
                while current_time <= end_time:
                    # Simple feature generation for forecast
                    features = pd.DataFrame([{
                        'hour': current_time.hour,
                        'day_of_week': current_time.weekday(),
                        'is_weekend': 1 if current_time.weekday() >= 5 else 0,
                        'is_business_hours': 1 if 9 <= current_time.hour <= 17 else 0,
                        'cpu_lag_1': 0.5,
                        'cpu_lag_2': 0.5,
                        'cpu_lag_6': 0.5,
                        'cpu_lag_24': 0.5,
                        'mem_lag_1': 0.5,
                        'mem_lag_2': 0.5,
                        'mem_lag_6': 0.5,
                        'mem_lag_24': 0.5,
                        'cpu_ma_10': 0.5,
                        'cpu_std_10': 0.05,
                        'mem_ma_10': 0.5,
                        'mem_std_10': 0.05,
                    }])
                    
                    cpu_pred, mem_pred = self.model.predict(features)
                    
                    # Estimate recommended nodes
                    predicted_load = cpu_pred * 3  # Assume 3 nodes baseline
                    recommended_nodes = max(1, int(predicted_load / 0.8))
                    
                    point = predictive_scaling_pb2.PredictionPoint(
                        timestamp=current_time.isoformat(),
                        cpu_forecast=cpu_pred,
                        memory_forecast=mem_pred,
                        recommended_nodes=recommended_nodes,
                        carbon_intensity=300.0  # Default carbon intensity
                    )
                    
                    forecast_points.append(point)
                    current_time += timedelta(minutes=interval_minutes)
                
                response = predictive_scaling_pb2.ForecastResponse(
                    forecast=forecast_points,
                    model_version=self.model_version
                )
                
                logger.info(f"Generated {len(forecast_points)} forecast points")
                RPC_REQUESTS.labels(method=method, status='success').inc()
                
                return response
                
            except Exception as e:
                logger.error(f"GetForecastWindow failed: {e}", exc_info=True)
                RPC_REQUESTS.labels(method=method, status='error').inc()
                context.abort(grpc.StatusCode.INTERNAL, str(e))
    
    def TriggerRetrain(self, request, context):
        """
        Manually trigger model retraining
        """
        method = 'TriggerRetrain'
        
        with RPC_LATENCY.labels(method=method).time():
            try:
                logger.info("Received TriggerRetrain request")
                
                # Import training modules
                from train import main as train_main
                
                # Run training
                result = train_main()
                
                if result == 0:
                    # Reload model
                    self._load_model()
                    
                    response = predictive_scaling_pb2.RetrainResponse(
                        success=True,
                        message="Model retrained successfully",
                        new_accuracy=self.accuracy,
                        model_version=self.model_version
                    )
                    
                    logger.info("Retraining successful")
                    RPC_REQUESTS.labels(method=method, status='success').inc()
                else:
                    response = predictive_scaling_pb2.RetrainResponse(
                        success=False,
                        message="Training failed",
                        new_accuracy=0.0,
                        model_version=self.model_version
                    )
                    
                    RPC_REQUESTS.labels(method=method, status='error').inc()
                
                return response
                
            except Exception as e:
                logger.error(f"TriggerRetrain failed: {e}", exc_info=True)
                RPC_REQUESTS.labels(method=method, status='error').inc()
                
                return predictive_scaling_pb2.RetrainResponse(
                    success=False,
                    message=str(e),
                    new_accuracy=0.0,
                    model_version=self.model_version
                )
    
    def GetModelHealth(self, request, context):
        """
        Get model health and metrics
        """
        method = 'GetModelHealth'
        
        with RPC_LATENCY.labels(method=method).time():
            try:
                response = predictive_scaling_pb2.HealthResponse(
                    model_version=self.model_version,
                    current_accuracy=self.accuracy,
                    last_trained=self.trained_at,
                    predictions_served=int(PREDICTIONS_SERVED._value.get()),
                    avg_latency_ms=0.0  # Calculate from histogram if needed
                )
                
                RPC_REQUESTS.labels(method=method, status='success').inc()
                return response
                
            except Exception as e:
                logger.error(f"GetModelHealth failed: {e}")
                RPC_REQUESTS.labels(method=method, status='error').inc()
                context.abort(grpc.StatusCode.INTERNAL, str(e))


def serve():
    """
    Start the gRPC server
    """
    # Start Prometheus metrics server
    metrics_port = int(os.getenv('METRICS_PORT', '9000'))
    start_http_server(metrics_port)
    logger.info(f"Prometheus metrics server started on port {metrics_port}")
    
    # Create gRPC server
    grpc_port = int(os.getenv('GRPC_PORT', '50054'))
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    
    predictive_scaling_pb2_grpc.add_PredictiveServiceServicer_to_server(
        PredictiveServicer(), server
    )
    
    server.add_insecure_port(f'[::]:{grpc_port}')
    server.start()
    
    logger.info(f"Predictive Scaling Engine gRPC server started on port {grpc_port}")
    logger.info("Ready to serve predictions...")
    
    try:
        server.wait_for_termination()
    except KeyboardInterrupt:
        logger.info("Shutting down...")
        server.stop(grace=5)


if __name__ == '__main__':
    serve()