#!/usr/bin/env python3
"""
Simple script to exercise a scale-down prediction (low CPU load).
Sends a PredictionRequest to the predictive engine and then triggers a consolidation (dry-run).
"""
import grpc
from datetime import datetime
import time
import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import predictive_scaling_pb2, predictive_scaling_pb2_grpc
import consolidation_engine_pb2, consolidation_engine_pb2_grpc

# Adjust these values as you like
PRED_HOST = "localhost:50054"
CONS_HOST = "localhost:50052"

# Simulate heterogeneous topology: example [4 cores, 1 core, 2 cores]
node_capacities = [4.0, 1.0, 2.0]

# Very low per-node CPU fraction to trigger scale-down
req_payload = predictive_scaling_pb2.PredictionRequest(
    timestamp=datetime.utcnow().isoformat() + 'Z',
    current_metrics={
        'cpu_current': 0.05,   # 5% per-node
        'mem_current': 0.10,   # 10% per-node
        'current_nodes': len(node_capacities)
    },
    environmental_signals={
        'carbon_intensity': 250.0,
        'temperature': 22.0,
        # send numeric signals instead of a JSON string so protobuf numeric maps accept the values
        'node_count': float(len(node_capacities)),
        'avg_node_capacity': float(sum(node_capacities) / len(node_capacities))
    }
)

def call_predictive():
    chan = grpc.insecure_channel(PRED_HOST)
    stub = predictive_scaling_pb2_grpc.PredictiveServiceStub(chan)
    print("Calling Predictive service...", PRED_HOST)
    resp = stub.PredictScaling(req_payload, timeout=10)
    print("Predictive response:")
    print("  action:", resp.action)
    print("  recommended_nodes:", resp.recommended_nodes)
    print("  predicted_cpu_usage:", resp.predicted_cpu_usage)
    print("  predicted_memory_usage:", resp.predicted_memory_usage)
    print("  confidence:", resp.confidence)
    try:
        print("  cost_analysis:", resp.cost_analysis)
    except Exception:
        pass
    return resp

def trigger_consolidation(dry_run=True):
    chan = grpc.insecure_channel(CONS_HOST)
    stub = consolidation_engine_pb2_grpc.ConsolidationEngineStub(chan)
    print("Triggering Consolidation (dry_run=%s)..." % dry_run)
    resp = stub.TriggerConsolidation(consolidation_engine_pb2.ConsolidationRequest(dry_run=dry_run), timeout=30)
    print("Consolidation response:")
    print("  success:", resp.success)
    print("  message:", resp.message)
    if hasattr(resp, 'affected_nodes'):
        print("  affected_nodes:", resp.affected_nodes)
    return resp

if __name__ == "__main__":
    pred = call_predictive()
    # small pause so logs have time to appear and to simulate real-world delay
    time.sleep(0.5)
    cons = trigger_consolidation(dry_run=True)
    print("\nDone.")