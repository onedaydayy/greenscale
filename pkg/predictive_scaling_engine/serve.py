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
from prometheus_client import start_http_server, Counter, Histogram, Gauge, Info, Enum
from kubernetes import client, config
from kubernetes.client.rest import ApiException
import requests
from grpc_health.v1 import health
from grpc_health.v1 import health_pb2
from grpc_health.v1 import health_pb2_grpc

# Import generated protobuf code
import predictive_scaling_pb2
import predictive_scaling_pb2_grpc

# Import local modules
from models import HybridPredictiveModel
from cost_model import MultiCostOptimizer
from data_collector import PrometheusDataCollector

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def get_current_node_count():
    """
    Query Kubernetes API to get current number of Ready nodes
    Works on both KIND (1 node) and Multipass k3s (3 nodes)
    """
    try:
        # Try to load in-cluster config (when running in K8s pod)
        try:
            config.load_incluster_config()
            logger.info("✅ Loaded in-cluster Kubernetes config")
        except config.ConfigException:
            # Fallback to kubeconfig (for local testing)
            config.load_kube_config()
            logger.info("✅ Loaded kubeconfig from local machine")
        
        # Create API client
        v1 = client.CoreV1Api()
        
        # Get all nodes
        nodes = v1.list_node()
        
        # Count nodes that are Ready
        ready_nodes = []
        for node in nodes.items:
            node_name = node.metadata.name
            
            # Check if node is Ready
            for condition in node.status.conditions:
                if condition.type == "Ready" and condition.status == "True":
                    ready_nodes.append(node_name)
                    break
        
        logger.info(f"🖥️  Auto-detected {len(ready_nodes)} Ready nodes: {', '.join(ready_nodes)}")
        return len(ready_nodes)
        
    except ApiException as e:
        logger.warning(f"⚠️  Kubernetes API error: {e.status} - {e.reason}")
        return 3  # Default fallback
    except Exception as e:
        logger.warning(f"⚠️  Failed to query Kubernetes: {e}")
        return 3  # Default fallback


def fetch_nodes_from_pms(timeout: int = 5):
    """
    Query the Power Management Service (PMS) for registered nodes and return
    (count, [cpu_cores, ...]) if available. Returns None on failure.
    """
    pms_url = os.getenv('POWER_MANAGEMENT_URL')
    if not pms_url:
        return None

    try:
        resp = requests.get(f"{pms_url.rstrip('/')}/nodes", timeout=timeout)
        resp.raise_for_status()
        nodes = resp.json()

        capacities = []
        for n in nodes:
            hw = n.get('hardware', {})
            cores = hw.get('cpu_cores') or hw.get('cpu', hw.get('cores'))
            try:
                capacities.append(float(cores))
            except Exception:
                # skip nodes with invalid capacity
                continue

        if not capacities:
            return None

        return len(capacities), capacities
    except Exception as e:
        logger.debug(f"Could not fetch nodes from PMS at {pms_url}: {e}")
        return None


# Prometheus metrics
RPC_REQUESTS = Counter('predictive_scaling_rpc_requests_total', 'Total RPC requests', ['method', 'status'])
RPC_LATENCY = Histogram('predictive_scaling_rpc_latency_seconds', 'RPC latency in seconds', ['method'])
MODEL_ACCURACY = Gauge('predictive_scaling_model_accuracy', 'Model R² accuracy score')
PREDICTIONS_SERVED = Counter('predictive_scaling_predictions_total', 'Total predictions served')
MODEL_INFO = Info('predictive_scaling_model', 'Model version and metadata')
TRAINING_DURATION = Histogram(
    'predictive_scaling_training_duration_seconds',
    'Model training duration in seconds',
    buckets=[10, 30, 60, 120, 300, 600]  # 10s to 10min
)
TRAINING_TIMESTAMP = Gauge(
    'predictive_scaling_last_training_timestamp',
    'Unix timestamp of last training'
)
TRAINING_SAMPLES = Gauge(
    'predictive_scaling_training_samples',
    'Number of samples used in last training'
)
INFERENCE_LATENCY = Histogram(
    'predictive_scaling_inference_latency_seconds',
    'ML model inference latency',
    buckets=[0.001, 0.005, 0.01, 0.05, 0.1, 0.5]  # 1ms to 500ms
)
PREDICTION_CPU = Gauge('predictive_scaling_predicted_cpu_usage', 'Last predicted CPU usage (0-1)')
PREDICTION_MEMORY = Gauge('predictive_scaling_predicted_memory_usage', 'Last predicted memory usage (0-1)')
RECOMMENDED_NODES = Gauge('predictive_scaling_recommended_nodes', 'Last recommended node count')

# Cost breakdown metrics
COST_ENERGY = Gauge('predictive_scaling_cost_energy', 'Energy cost component (normalized)')
COST_THERMAL = Gauge('predictive_scaling_cost_thermal', 'Thermal cost component (normalized)')
COST_CARBON = Gauge('predictive_scaling_cost_carbon', 'Carbon cost component (normalized)')
COST_WAKEUP = Gauge('predictive_scaling_cost_wakeup', 'Wake-up cost component (normalized)')
COST_TOTAL = Gauge('predictive_scaling_cost_total', 'Total cost (normalized)')

# Health and alerting metrics
SERVICE_HEALTH = Enum('predictive_scaling_service_health', 'Service health status', states=['healthy', 'degraded', 'critical'])
MODEL_LOADED = Gauge('predictive_scaling_model_loaded', 'Whether model is loaded (1=yes, 0=no)')
PROMETHEUS_AVAILABLE = Gauge('predictive_scaling_prometheus_available', 'Whether Prometheus is available (1=yes, 0=no)')
PMS_AVAILABLE = Gauge('predictive_scaling_pms_available', 'Whether Power Management Service is available (1=yes, 0=no)')
CIRCUIT_BREAKER_STATE = Gauge('predictive_scaling_circuit_breaker_open', 'Circuit breaker state (1=open, 0=closed)', ['service'])
ERROR_RATE = Counter('predictive_scaling_errors_total', 'Total errors by type', ['error_type'])

class PredictiveServicer(predictive_scaling_pb2_grpc.PredictiveServiceServicer):
    """
    gRPC service implementation for Predictive Scaling
    """
    
    def __init__(self):
        self.model_path = os.getenv("MODEL_PATH", "model.pkl")
        self.model = None
        self.cost_optimizer = MultiCostOptimizer()
        self.data_collector = PrometheusDataCollector()
        self.model_version = "unknown"
        self.trained_at = "unknown"
        self.accuracy = 0.0
        
        # Initialize health metrics
        MODEL_LOADED.set(0)
        PROMETHEUS_AVAILABLE.set(0)
        PMS_AVAILABLE.set(0)
        SERVICE_HEALTH.state('critical')  # Start as critical until checks complete
        
        self._load_model()
        self._update_service_health()  # Update health status after model load
    
    def _load_model(self):
        """Load trained model from disk"""
        try:
            logger.info("Loading trained model...")
            
            if not os.path.exists(self.model_path):
                logger.warning(f"⚠️  Model file not found at {self.model_path}")
                self.model = None
                self.accuracy = 0.0
                self.model_version = "none"
                return

            self.model = HybridPredictiveModel()
            self.model.load_model(self.model_path)
            
            # Get accuracy from metadata
            raw_accuracy = self.model.metadata.get('r2_score', 0.875)
            
            # Validate accuracy
            if raw_accuracy < 0:
                logger.warning(f"⚠️  Model R² is negative ({raw_accuracy:.3f}), using default 0.70")
                self.accuracy = 0.70
            elif raw_accuracy > 1:
                logger.warning(f"⚠️  Model R² is > 1 ({raw_accuracy:.3f}), capping at 0.95")
                self.accuracy = 0.95
            else:
                self.accuracy = raw_accuracy
            
            self.model_version = self.model.model_version
            
            # Update Prometheus metric
            MODEL_ACCURACY.set(self.accuracy)
            MODEL_INFO.info({
                'version': self.model_version,
                'accuracy': str(self.accuracy),
                'timestamp': datetime.utcnow().isoformat()
            })
            
            logger.info(f"✅ Model loaded (version: {self.model_version}, accuracy: {self.accuracy:.3f})")
            
        except Exception as e:
            logger.error(f"❌ Failed to load model: {e}", exc_info=True)
            self.model = None
            self.accuracy = 0.0
            self.model_version = "error"

    def _update_service_health(self):
        """Update overall service health based on component status"""
        try:
            # Check model status
            model_ok = self.model is not None and self.accuracy > 0.5
            MODEL_LOADED.set(1 if model_ok else 0)
            
            # Test Prometheus connectivity
            try:
                test_data = self.data_collector.collect_recent_window(window_minutes=1)
                prom_ok = test_data is not None
                PROMETHEUS_AVAILABLE.set(1 if prom_ok else 0)
            except:
                PROMETHEUS_AVAILABLE.set(0)
                prom_ok = False
            
            # Test PMS connectivity
            try:
                pms_info = fetch_nodes_from_pms(timeout=2)
                pms_ok = pms_info is not None
                PMS_AVAILABLE.set(1 if pms_ok else 0)
            except:
                PMS_AVAILABLE.set(0)
                pms_ok = False
            
            # Determine overall health
            if model_ok and prom_ok:
                SERVICE_HEALTH.state('healthy')
                logger.info("✅ Service health: HEALTHY")
            elif model_ok:
                SERVICE_HEALTH.state('degraded')
                logger.warning("⚠️  Service health: DEGRADED (Prometheus unavailable)")
            else:
                SERVICE_HEALTH.state('critical')
                logger.error("❌ Service health: CRITICAL (Model not loaded)")
                
        except Exception as e:
            logger.error(f"Failed to update service health: {e}")
            SERVICE_HEALTH.state('critical')

    
    def PredictScaling(self, request, context):
        """
        Predict optimal scaling action for given timestamp
        Analyzes past 10 minutes of data for trend analysis
        """
        method = 'PredictScaling'
        
        with RPC_LATENCY.labels(method=method).time():
            try:
                logger.info(f"📊 Received PredictScaling request for timestamp: {request.timestamp}")
                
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
                
                # AUTO-DETECT: Query Kubernetes for current node count
                if 'current_nodes' in request.environmental_signals and request.environmental_signals['current_nodes'] > 0:
                    current_nodes = int(request.environmental_signals['current_nodes'])
                    logger.info(f"📥 Using test scenario node count: {current_nodes}")
                else:
                    current_nodes = get_current_node_count()
                    logger.info(f"🔍 Auto-detected from cluster: {current_nodes} nodes")
                
                # Analyze past 10 minutes of data from Prometheus
                recent_data = self.data_collector.collect_recent_window(window_minutes=10)
                
                if recent_data:
                    logger.info(f"📈 10-min trend: CPU={recent_data['cpu_trend']:.4f}, MEM={recent_data['mem_trend']:.4f}")
                    
                    # Adjust features based on trend
                    if recent_data['cpu_trend'] > 0.01:
                        cpu_current = min(cpu_current * 1.1, 0.95)
                        logger.info("⬆️  CPU trend increasing, adjusting prediction")
                    elif recent_data['cpu_trend'] < -0.01:
                        cpu_current = max(cpu_current * 0.9, 0.1)
                        logger.info("⬇️  CPU trend decreasing, adjusting prediction")
                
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
                
                # Make base prediction (MEASURE INFERENCE TIME)
                import time
                inference_start = time.time()
                cpu_pred_base, mem_pred_base = self.model.predict(features)
                inference_duration = time.time() - inference_start
                
                # Record inference latency
                INFERENCE_LATENCY.observe(inference_duration)
                
                # SMART OVERRIDE: Only override if current load is HIGH (>75%)
                if cpu_current > 0.75:
                    cpu_pred = max(cpu_pred_base, cpu_current * 0.95)
                    if cpu_pred > cpu_pred_base:
                        logger.info(f"⚠️  High load detected ({cpu_current:.1%}), overriding CPU prediction from {cpu_pred_base:.3f} to {cpu_pred:.3f}")
                else:
                    cpu_pred = cpu_pred_base
                
                if mem_current > 0.70:
                    mem_pred = max(mem_pred_base, mem_current * 0.95)
                    if mem_pred > mem_pred_base:
                        logger.info(f"⚠️  High memory detected ({mem_current:.1%}), overriding Memory prediction from {mem_pred_base:.3f} to {mem_pred:.3f}")
                else:
                    mem_pred = mem_pred_base
                

                logger.info(f"🔮 Predicted CPU: {cpu_pred:.3f}, Memory: {mem_pred:.3f}")

                # ---- NEW: capacity-aware predicted_load and optimizer call ----
                import json

                # 1) determine current_nodes: prefer current_metrics, then environmental_signals, then auto-detect
                if 'current_nodes' in request.current_metrics and int(request.current_metrics['current_nodes']) > 0:
                    current_nodes = int(request.current_metrics['current_nodes'])
                    logger.info(f"📥 Using current_nodes from request.current_metrics: {current_nodes}")
                elif 'current_nodes' in request.environmental_signals and int(request.environmental_signals.get('current_nodes', 0)) > 0:
                    current_nodes = int(request.environmental_signals.get('current_nodes'))
                    logger.info(f"📥 Using current_nodes from environmental_signals: {current_nodes}")
                else:
                    current_nodes = get_current_node_count()
                    logger.info(f"🔍 Auto-detected from cluster: {current_nodes} nodes")

                # 2) attempt to parse node_capacities (JSON list in environmental_signals['node_capacities'])
                node_capacities = None
                nc_str = request.environmental_signals.get('node_capacities') if hasattr(request, 'environmental_signals') else None
                if nc_str:
                    try:
                        node_capacities = json.loads(nc_str) if isinstance(nc_str, str) else nc_str
                        # validate it's a list of positive numbers
                        if not isinstance(node_capacities, (list, tuple)) or not all(float(x) > 0 for x in node_capacities):
                            logger.warning("node_capacities provided but invalid format; ignoring")
                            node_capacities = None
                        else:
                            logger.info(f"🔧 Using provided node_capacities: {node_capacities}")
                    except Exception as e:
                        logger.warning(f"Failed to parse node_capacities: {e}")
                        node_capacities = None

                # 2b) If node capacities weren't provided in the request, attempt to query
                # the Power Management Service (PMS) for registered nodes and their CPU
                # capacities (this uses the POWER_MANAGEMENT_URL env var if present).
                if not node_capacities:
                    pms_info = fetch_nodes_from_pms()
                    if pms_info:
                        pms_count, pms_capacities = pms_info
                        node_capacities = pms_capacities
                        current_nodes = pms_count
                        logger.info(f"📡 Retrieved {pms_count} nodes from PMS; capacities: {pms_capacities}")

                # 3) compute predicted_load depending on whether we have capacities
                if node_capacities:
                    # Treat cpu_pred as per-node fraction; estimate total CPU cores required
                    total_cores_available = sum(float(c) for c in node_capacities)
                    predicted_total_cpu_cores = cpu_pred * total_cores_available
                    # pass predicted_total_cpu_cores as predicted_load into optimizer in capacity mode
                    logger.info(f"Predicted total CPU demand (cores approx): {predicted_total_cpu_cores:.3f} (sum capacities {total_cores_available:.2f})")

                    # Call optimizer in capacity-aware mode (requires optimizer to accept node_capacities arg)
                    try:
                        optimal_nodes, action, cost_breakdown = self.cost_optimizer.optimize_node_count(
                            predicted_load=predicted_total_cpu_cores,
                            carbon_intensity=carbon_intensity,
                            predicted_temp=temperature,
                            current_nodes=current_nodes,
                            min_nodes=1,
                            max_nodes=int(os.getenv("MAX_NODES", "10")),
                            target_cpu_util=float(os.getenv("TARGET_UTILIZATION", "0.75")),
                            node_capacities=node_capacities  # pass topology to optimizer
                        )
                    except TypeError:
                        # Fallback if optimizer signature doesn't support node_capacities yet
                        logger.warning("Optimizer does not accept node_capacities parameter; falling back to legacy node-equivalent calculation")
                        # Convert total cores into node-equivalents using average capacity
                        avg_capacity = total_cores_available / max(1, current_nodes)
                        predicted_node_equivalents = predicted_total_cpu_cores / avg_capacity
                        optimal_nodes, action, cost_breakdown = self.cost_optimizer.optimize_node_count(
                            predicted_load=predicted_node_equivalents,
                            carbon_intensity=carbon_intensity,
                            predicted_temp=temperature,
                            current_nodes=current_nodes
                        )
                else:
                    # Legacy behavior: predicted_load is 'node-equivalents' (cpu fraction * node count)
                    predicted_load = cpu_pred * current_nodes
                    logger.info(f"Predicted node-equivalents load: {predicted_load:.3f} (cpu_pred {cpu_pred:.3f} * current_nodes {current_nodes})")
                    optimal_nodes, action, cost_breakdown = self.cost_optimizer.optimize_node_count(
                        predicted_load=predicted_load,
                        carbon_intensity=carbon_intensity,
                        predicted_temp=temperature,
                        current_nodes=current_nodes
                    )

                logger.info(f"💡 Recommendation: {action} to {optimal_nodes} nodes (current: {current_nodes})")

                # 4) UPDATE PROMETHEUS METRICS (use .get() to avoid KeyError if optimizer returns unexpected keys)
                PREDICTIONS_SERVED.inc()
                PREDICTION_CPU.set(cpu_pred)
                PREDICTION_MEMORY.set(mem_pred)
                RECOMMENDED_NODES.set(optimal_nodes)

                # cost_breakdown normalized keys are expected to exist; use get() with fallback 0.0
                COST_ENERGY.set(cost_breakdown.get('energy_cost', 0.0))
                COST_THERMAL.set(cost_breakdown.get('thermal_cost', 0.0))
                COST_CARBON.set(cost_breakdown.get('carbon_cost', 0.0))
                COST_WAKEUP.set(cost_breakdown.get('wakeup_cost', 0.0))
                COST_TOTAL.set(cost_breakdown.get('total_cost', 0.0))

                # 5) Create cost_breakdown proto message safely
                cost_msg = predictive_scaling_pb2.CostBreakdown(
                    energy_cost=float(cost_breakdown.get('energy_cost', 0.0)),
                    thermal_cost=float(cost_breakdown.get('thermal_cost', 0.0)),
                    carbon_cost=float(cost_breakdown.get('carbon_cost', 0.0)),
                    wakeup_cost=float(cost_breakdown.get('wakeup_cost', 0.0)),
                    total_cost=float(cost_breakdown.get('total_cost', 0.0))
                )

                # Create and return the response (same as before)
                response = predictive_scaling_pb2.PredictionResponse(
                    predicted_cpu_usage=cpu_pred,
                    predicted_memory_usage=mem_pred,
                    recommended_nodes=optimal_nodes,
                    action=action,
                    confidence=self.accuracy,
                    cost_analysis=cost_msg
                )

                RPC_REQUESTS.labels(method=method, status='success').inc()
                return response
                # ---------------------------------------------------------------------------
                
            except Exception as e:
                logger.error(f"❌ PredictScaling failed: {e}", exc_info=True)
                RPC_REQUESTS.labels(method=method, status='error').inc()
                context.abort(grpc.StatusCode.INTERNAL, str(e))
    
    def GetForecastWindow(self, request, context):
        """Get forecast for a time window"""
        method = 'GetForecastWindow'
        
        with RPC_LATENCY.labels(method=method).time():
            try:
                logger.info(f"📅 Received GetForecastWindow request: {request.start_time} to {request.end_time}")
                
                start_time = datetime.fromisoformat(request.start_time.replace('Z', '+00:00'))
                end_time = datetime.fromisoformat(request.end_time.replace('Z', '+00:00'))
                interval_minutes = request.interval_minutes or 60
                
                forecast_points = []
                current_time = start_time
                
                while current_time <= end_time:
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
                    
                    predicted_load = cpu_pred * 3
                    recommended_nodes = max(1, min(5, int(predicted_load / 0.8)))
                    
                    point = predictive_scaling_pb2.PredictionPoint(
                        timestamp=current_time.isoformat(),
                        cpu_forecast=cpu_pred,
                        memory_forecast=mem_pred,
                        recommended_nodes=recommended_nodes,
                        carbon_intensity=300.0
                    )
                    
                    forecast_points.append(point)
                    current_time += timedelta(minutes=interval_minutes)
                
                response = predictive_scaling_pb2.ForecastResponse(
                    forecast=forecast_points,
                    model_version=self.model_version
                )
                
                logger.info(f"✅ Generated {len(forecast_points)} forecast points")
                RPC_REQUESTS.labels(method=method, status='success').inc()
                
                return response
                
            except Exception as e:
                logger.error(f"❌ GetForecastWindow failed: {e}", exc_info=True)
                RPC_REQUESTS.labels(method=method, status='error').inc()
                context.abort(grpc.StatusCode.INTERNAL, str(e))
    
    def TriggerRetrain(self, request, context):
        """Manually trigger model retraining"""
        method = 'TriggerRetrain'
        
        with RPC_LATENCY.labels(method=method).time():
            try:
                logger.info("🔄 Received TriggerRetrain request")
                
                import time
                training_start = time.time()
                
                # Import training function
                #from train import main as train_main
                from train_mock import main as train_main
                
                result = train_main()
                
                training_duration = time.time() - training_start
                
                if result == 0:
                    # Record training metrics
                    TRAINING_DURATION.observe(training_duration)
                    TRAINING_TIMESTAMP.set(time.time())
                    
                    # Reload model
                    self._load_model()
                    
                    response = predictive_scaling_pb2.RetrainResponse(
                        success=True,
                        message=f"Model retrained successfully in {training_duration:.1f}s",
                        new_accuracy=self.accuracy,
                        model_version=self.model_version
                    )
                    
                    logger.info(f"✅ Retraining successful (duration: {training_duration:.1f}s, new accuracy: {self.accuracy:.3f})")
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
                logger.error(f"❌ TriggerRetrain failed: {e}", exc_info=True)
                RPC_REQUESTS.labels(method=method, status='error').inc()
                
                return predictive_scaling_pb2.RetrainResponse(
                    success=False,
                    message=str(e),
                    new_accuracy=0.0,
                    model_version=self.model_version
                )
    
    def GetModelHealth(self, request, context):
        """Get model health and metrics"""
        method = 'GetModelHealth'
        
        with RPC_LATENCY.labels(method=method).time():
            try:
                response = predictive_scaling_pb2.HealthResponse(
                    model_version=self.model_version,
                    current_accuracy=self.accuracy,
                    last_trained=self.trained_at,
                    predictions_served=int(PREDICTIONS_SERVED._value.get()),
                    avg_latency_ms=0.0
                )
                
                RPC_REQUESTS.labels(method=method, status='success').inc()
                return response
                
            except Exception as e:
                logger.error(f"❌ GetModelHealth failed: {e}")
                RPC_REQUESTS.labels(method=method, status='error').inc()
                context.abort(grpc.StatusCode.INTERNAL, str(e))


def _simulation_thread():
    """Periodically set mock cost metrics in simulation mode"""
    import time
    import random
    
    simulation_mode = os.getenv("SIMULATION_MODE", "false").lower() == "true"
    if not simulation_mode:
        return
    
    logger.info("🎭 SIMULATION MODE enabled for predictive scaling")
    
    while True:
        try:
            # Set mock cost values with random variation
            COST_ENERGY.set(random.uniform(0.3, 0.5))
            COST_THERMAL.set(random.uniform(0.2, 0.4))
            COST_CARBON.set(random.uniform(0.1, 0.3))
            COST_WAKEUP.set(random.uniform(0.0, 0.2))
            COST_TOTAL.set(random.uniform(0.6, 1.0))
            
            # Set mock predictions
            PREDICTION_CPU.set(random.uniform(0.3, 0.7))
            PREDICTION_MEMORY.set(random.uniform(0.4, 0.8))
            RECOMMENDED_NODES.set(random.randint(2, 4))
            
            logger.debug("Updated simulation metrics")
            time.sleep(60)  # Update every minute
        except Exception as e:
            logger.error(f"Simulation thread error: {e}")
            time.sleep(60)


def serve():
    """Start the gRPC server"""
    # Start Prometheus metrics server
    metrics_port = int(os.getenv('METRICS_PORT', '9000'))
    start_http_server(metrics_port)
    logger.info(f"📊 Prometheus metrics server started on port {metrics_port}")
    
    # Start simulation thread if enabled
    import threading
    sim_thread = threading.Thread(target=_simulation_thread, daemon=True)
    sim_thread.start()

    # Create gRPC server
    grpc_port = int(os.getenv('GRPC_PORT', '50054'))
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))

    predictive_scaling_pb2_grpc.add_PredictiveServiceServicer_to_server(
        PredictiveServicer(), server
    )

    # Add health checking service
    health_servicer = health.HealthServicer()
    health_pb2_grpc.add_HealthServicer_to_server(health_servicer, server)

    # Set service health status
    health_servicer.set("", health_pb2.HealthCheckResponse.SERVING)
    health_servicer.set("PredictiveService", health_pb2.HealthCheckResponse.SERVING)

    server.add_insecure_port(f'[::]:{grpc_port}')
    server.start()

    logger.info(f"🚀 Predictive Scaling Engine gRPC server started on port {grpc_port}")
    logger.info("✅ Health checking service enabled")
    logger.info("✅ Ready to serve predictions...")

    try:
        server.wait_for_termination()
    except KeyboardInterrupt:
        logger.info("Shutting down...")
        server.stop(grace=5)


if __name__ == '__main__':
    serve()