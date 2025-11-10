import grpc
from datetime import datetime
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import predictive_scaling_pb2, predictive_scaling_pb2_grpc
import consolidation_engine_pb2, consolidation_engine_pb2_grpc

# Predictive call (very high CPU to force scale_up)
pchan = grpc.insecure_channel('localhost:50054')
pstub = predictive_scaling_pb2_grpc.PredictiveServiceStub(pchan)
preq = predictive_scaling_pb2.PredictionRequest(
    timestamp=datetime.utcnow().isoformat() + 'Z',
    current_metrics={'cpu_current': 0.95, 'mem_current': 0.9, 'current_nodes': 2},
    environmental_signals={'carbon_intensity': 250.0, 'temperature': 22.0}
)
pred = pstub.PredictScaling(preq, timeout=10)
print("Predict:", pred.action, pred.recommended_nodes, pred.confidence)

# Trigger consolidation (dry-run) right after
cchan = grpc.insecure_channel('localhost:50052')
cstub = consolidation_engine_pb2_grpc.ConsolidationEngineStub(cchan)
cres = cstub.TriggerConsolidation(consolidation_engine_pb2.ConsolidationRequest(dry_run=True), timeout=20)
print("Consolidation response:", cres.message)