import os
from concurrent import futures
import logging

import grpc
import consolidation_engine_pb2 as pb2
import consolidation_engine_pb2_grpc as pb2_grpc
from signals_pb2 import LocationRequest, ZoneRequest  # type: ignore
import signals_pb2_grpc as signals_pb2_grpc  # type: ignore

from datetime import datetime
import predictive_scaling_pb2
import predictive_scaling_pb2_grpc

from prometheus_client import Counter, Histogram, Gauge, start_http_server
import requests


def _get_signals_stub():
    addr = os.getenv(
        "SUSTAINABILITY_SIGNALS_ADDR",
        "sustainability-signals.greenscale.svc.cluster.local:50053",
    )
    channel = grpc.insecure_channel(addr)
    return signals_pb2_grpc.SustainabilitySignalsStub(channel)

def _get_predictive_stub():
    """Get gRPC stub for Predictive Scaling Engine"""
    addr = os.getenv(
        "PREDICTIVE_SCALING_ADDR",
        "predictive-scaling-engine.greenscale.svc.cluster.local:50054"
    )
    channel = grpc.insecure_channel(addr)
    return predictive_scaling_pb2_grpc.PredictiveServiceStub(channel)

# Prometheus client metrics
RPC_REQUESTS = Counter("consolidation_engine_rpc_requests_total", "Total RPC requests", ["method"]) 
RPC_ERRORS = Counter("consolidation_engine_rpc_errors_total", "Total RPC errors", ["method"]) 
RPC_LATENCY = Histogram("consolidation_engine_rpc_latency_seconds", "RPC latency in seconds", ["method"]) 
GAUGE_CARBON = Gauge("consolidation_engine_last_carbon_g_per_kwh", "Last observed carbon intensity (gCO2/kWh)")
GAUGE_TEMP = Gauge("consolidation_engine_last_zone_temperature_c", "Last observed zone temperature (C)")
GAUGE_CPU = Gauge("consolidation_engine_cluster_cpu_utilization_ratio", "Cluster CPU utilization (0-1)")
GAUGE_MEM = Gauge("consolidation_engine_cluster_memory_utilization_ratio", "Cluster memory utilization (0-1)")


def _start_metrics_server():
    mport = int(os.getenv("METRICS_PORT", "9000"))
    start_http_server(mport)
    logging.info("ConsolidationEngine metrics server on :%d", mport)


def _query_prometheus(promql: str) -> float | None:
    base = os.getenv(
        "PROMETHEUS_BASE_URL",
        "http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090",
    )
    try:
        r = requests.get(f"{base}/api/v1/query", params={"query": promql}, timeout=3)
        r.raise_for_status()
        data = r.json()["data"]["result"]
        if not data:
            return None
        return float(data[0]["value"][1])
    except Exception as e:
        logging.warning("Prometheus query failed: %s", e)
        return None


class ConsolidationEngineServicer(pb2_grpc.ConsolidationEngineServicer):
    def TriggerConsolidation(self, request, context):  # noqa: N802
        """
        Trigger consolidation with ML-guided recommendations
        """
        RPC_REQUESTS.labels("TriggerConsolidation").inc()
        with RPC_LATENCY.labels("TriggerConsolidation").time():
            logging.info("🔄 Consolidation triggered (dry_run=%s)", request.dry_run)
            
            # Get current metrics from Prometheus
            cpu = _query_prometheus('1 - avg(rate(node_cpu_seconds_total{mode="idle"}[2m]))')
            mem = _query_prometheus('1 - (sum(node_memory_MemAvailable_bytes)/sum(node_memory_MemTotal_bytes))')
            
            # Get sustainability signals
            location = os.getenv("DEFAULT_LOCATION", "local")
            zone = os.getenv("DEFAULT_ZONE", "z0")
            
            # Default values
            carbon_intensity = 300.0
            temperature = 22.0
            message = "consolidation scheduled"
            affected_nodes = []
            
            try:
                # Get environmental signals
                signals_stub = _get_signals_stub()
                ci = signals_stub.GetCarbonIntensity(
                    pb2.LocationRequest(location=location)
                )
                th = signals_stub.GetThermalData(
                    pb2.ZoneRequest(zone=zone)
                )
                carbon_intensity = ci.grams_co2_per_kwh
                temperature = th.temperature_c
                
                GAUGE_CARBON.set(carbon_intensity)
                GAUGE_TEMP.set(temperature)
                
                logging.info(f"🌍 Environment: Carbon={carbon_intensity:.0f} gCO2/kWh, Temp={temperature:.1f}°C")
                
            except Exception as e:
                logging.warning(f"⚠️  Failed to get sustainability signals: {e}")
            
            try:
                # Consult Predictive Scaling Engine
                logging.info("🤖 Consulting ML-based predictive engine...")
                pred_stub = _get_predictive_stub()
                
                pred_request = predictive_scaling_pb2.PredictionRequest(
                    timestamp=datetime.utcnow().isoformat() + "Z",
                    current_metrics={
                        'cpu_current': cpu if cpu else 0.5,
                        'cpu_lag': cpu if cpu else 0.5,
                        'mem_current': mem if mem else 0.5,
                        'mem_lag': mem if mem else 0.5
                    },
                    environmental_signals={
                        'carbon_intensity': carbon_intensity,
                        'temperature': temperature
                        # Let predictive engine auto-detect current_nodes
                    }
                )
                
                pred_response = pred_stub.PredictScaling(pred_request)
                
                logging.info(
                    f"🔮 ML Prediction: {pred_response.action} to {pred_response.recommended_nodes} nodes "
                    f"(confidence: {pred_response.confidence:.1%}, "
                    f"predicted CPU: {pred_response.predicted_cpu_usage:.1%}, "
                    f"predicted MEM: {pred_response.predicted_memory_usage:.1%})"
                )
                
                # Use ML recommendation if confidence is sufficient
                if pred_response.confidence > 0.70:
                    message = (
                        f"🤖 ML-guided consolidation: {pred_response.action} "
                        f"(predicted CPU: {pred_response.predicted_cpu_usage:.1%}, "
                        f"recommended nodes: {pred_response.recommended_nodes}, "
                        f"confidence: {pred_response.confidence:.1%})"
                    )
                    
                    # Map action to affected nodes
                    all_nodes = ["k3s-master", "k3s-agent1", "k3s-agent2"]
                    
                    if pred_response.action == "scale_down":
                        # Infer current nodes from recommendation
                        current_nodes = pred_response.recommended_nodes + 1
                        active_nodes = all_nodes[:current_nodes]
                        target_nodes = all_nodes[:pred_response.recommended_nodes]
                        affected_nodes = [n for n in active_nodes if n not in target_nodes]
                        logging.info(f"💤 Recommendation: Power OFF {', '.join(affected_nodes)}")
                        
                    elif pred_response.action == "scale_up":
                        # Infer current nodes from recommendation
                        current_nodes = pred_response.recommended_nodes - 1
                        active_nodes = all_nodes[:current_nodes]
                        target_nodes = all_nodes[:pred_response.recommended_nodes]
                        affected_nodes = [n for n in target_nodes if n not in active_nodes]
                        logging.info(f"⚡ Recommendation: Power ON {', '.join(affected_nodes)}")
                        
                    else:  # maintain
                        affected_nodes = []
                        logging.info("➡️  Recommendation: Maintain current configuration")
                    
                else:
                    logging.warning(
                        f"⚠️  ML confidence low ({pred_response.confidence:.1%}), "
                        f"using rule-based fallback"
                    )
                    message = f"⚠️  Rule-based consolidation (ML confidence: {pred_response.confidence:.1%})"
                    affected_nodes = []
                    
            except Exception as e:
                logging.error(f"❌ Failed to get predictive recommendation: {e}")
                RPC_ERRORS.labels("TriggerConsolidation").inc()
                message = "⚠️  consolidation scheduled (predictive unavailable)"
                affected_nodes = []

            # Update Prometheus metrics
            if cpu is not None:
                GAUGE_CPU.set(cpu)
                message += f" | cpu={cpu:.2%}"
            if mem is not None:
                GAUGE_MEM.set(mem)
                message += f", mem={mem:.2%}"

            return pb2.ConsolidationStatus(
                success=True,
                message=message,
                affected_nodes=affected_nodes,
            )
    # def TriggerConsolidation(self, request, context):  # noqa: N802
    #     RPC_REQUESTS.labels("TriggerConsolidation").inc()
    #     with RPC_LATENCY.labels("TriggerConsolidation").time():
    #         logging.info("Consolidation triggered (dry_run=%s)", request.dry_run)
    #         # Consult signals to decide potential migration targets or timing (dummy output).
    #         location = os.getenv("DEFAULT_LOCATION", "local")
    #         zone = os.getenv("DEFAULT_ZONE", "z0")
    #         try:
    #             stub = _get_signals_stub()
    #             ci = stub.GetCarbonIntensity(LocationRequest(location=location))
    #             th = stub.GetThermalData(ZoneRequest(zone=zone))
    #             GAUGE_CARBON.set(ci.grams_co2_per_kwh)
    #             GAUGE_TEMP.set(th.temperature_c)
    #             message = (
    #                 f"consolidation scheduled using signals: {ci.grams_co2_per_kwh} gCO2/kWh, "
    #                 f"{th.temperature_c}C@{zone}"
    #             )
    #         except Exception as e:
    #             logging.warning("Failed to fetch sustainability signals: %s", e)
    #             RPC_ERRORS.labels("TriggerConsolidation").inc()
    #             message = "consolidation scheduled (signals unavailable)"

    #     # Query cluster CPU/memory from Prometheus (best-effort)
    #     cpu_q = '1 - avg(rate(node_cpu_seconds_total{mode="idle"}[2m]))'
    #     mem_q = '1 - (sum(node_memory_MemAvailable_bytes)/sum(node_memory_MemTotal_bytes))'
    #     cpu = _query_prometheus(cpu_q)
    #     mem = _query_prometheus(mem_q)
    #     if cpu is not None:
    #         GAUGE_CPU.set(cpu)
    #     if mem is not None:
    #         GAUGE_MEM.set(mem)
    #     if cpu is not None or mem is not None:
    #         extra = []
    #         if cpu is not None:
    #             extra.append(f"cpu={cpu:.2f}")
    #         if mem is not None:
    #             extra.append(f"mem={mem:.2f}")
    #         message = message + " | " + ", ".join(extra)

    #     return pb2.ConsolidationStatus(
    #         success=True,
    #         message=message,
    #         affected_nodes=["node-1", "node-2"],
    #     )


def serve():
    logging.basicConfig(level=logging.INFO)
    _start_metrics_server()
    port = int(os.getenv("PORT", "50051"))
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    pb2_grpc.add_ConsolidationEngineServicer_to_server(ConsolidationEngineServicer(), server)
    server.add_insecure_port(f"[::]:{port}")
    logging.info("ConsolidationEngine gRPC server listening on port %d", port)
    server.start()
    server.wait_for_termination()


if __name__ == "__main__":
    serve()
