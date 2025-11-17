"""Consolidation Engine gRPC Service.

This service provides asynchronous workload consolidation and node power management
for the GreenScale energy-aware scheduling system.

Key Responsibilities:
- Analyze cluster utilization and identify consolidation opportunities
- Coordinate pod migrations from underutilized nodes
- Power down idle nodes to save energy
- Integrate with ML predictions for intelligent scaling decisions
- Track energy savings and cost reduction metrics
"""

import os
import logging
import time
import threading
import json
from concurrent import futures
from typing import List
from datetime import datetime, timedelta

import grpc

# gRPC health checking
from grpc_health.v1 import health
from grpc_health.v1 import health_pb2
from grpc_health.v1 import health_pb2_grpc

# Optional: grpc_reflection for debugging with grpcurl
try:
    from grpc_reflection.v1alpha import reflection
    REFLECTION_AVAILABLE = True
except ImportError:
    REFLECTION_AVAILABLE = False
    logging.warning("grpc_reflection not available. Service will run without reflection support.")

# Import proto generated code
import consolidation_engine_pb2 as pb2
import consolidation_engine_pb2_grpc as pb2_grpc
from signals_pb2 import LocationRequest, ZoneRequest

# Import new modular components
from metrics import (
    start_metrics_server,
    query_prometheus,
    get_node_metrics,
    # Metrics
    RPC_REQUESTS,
    RPC_ERRORS,
    RPC_LATENCY,
    CARBON_INTENSITY,
    ZONE_TEMPERATURE,
    CLUSTER_CPU,
    CLUSTER_MEMORY,
    CONSOLIDATIONS_EXECUTED,
    CONSOLIDATIONS_FAILED,
    ENERGY_SAVED_KWH,
    COST_SAVED_USD,
    PODS_MIGRATED,
    PODS_EVICTED,
    NODES_CORDONED,
    NODES_POWERED_DOWN,
    INTEGRATION_HEALTH,
    MIGRATION_DURATION,
    PLACEMENT_NOTIFICATIONS,
    CONSOLIDATIONS_PER_NODE,
)
from integrations import (
    get_signals_stub,
    check_power_management_health,
    check_all_integrations,
)
from analysis import analyze_consolidation_opportunities
from power_integration import power_down_node, calculate_energy_savings
from k8s_integration import migrate_pods


# ============================================================================
# CONSOLIDATION ENGINE SERVICE
# ============================================================================

class ConsolidationEngineServicer(pb2_grpc.ConsolidationEngineServicer):
    """gRPC servicer for Consolidation Engine."""

    def __init__(self):
        """Initialize the Consolidation Engine servicer."""
        self.periodic_thread = None
        self.running = False

        # Track recent placements from Decision Engine to avoid conflicts
        self.recent_placements = {}  # {node_name: timestamp}
        self.placement_cooldown_seconds = int(os.getenv("PLACEMENT_COOLDOWN_SECONDS", "300"))  # 5 minutes

        # Track last consolidation time to prevent too frequent consolidations
        self.last_consolidation_time = None
        self.consolidation_cooldown_seconds = int(os.getenv("CONSOLIDATION_COOLDOWN_SECONDS", "600"))  # 10 minutes

        # Integration status
        self.decision_engine_integration_enabled = os.getenv("DECISION_ENGINE_INTEGRATION", "true").lower() == "true"

        logging.info(
            f"ConsolidationEngine initialized: "
            f"placement_cooldown={self.placement_cooldown_seconds}s, "
            f"consolidation_cooldown={self.consolidation_cooldown_seconds}s, "
            f"decision_engine_integration={self.decision_engine_integration_enabled}"
        )

    def start_periodic_analysis(self):
        """Start periodic consolidation analysis in a background thread."""
        self.running = True
        self.periodic_thread = threading.Thread(target=self._periodic_consolidation)
        self.periodic_thread.daemon = True
        self.periodic_thread.start()
        logging.info("Started periodic consolidation analysis thread")

    def stop_periodic_analysis(self):
        """Stop periodic consolidation analysis."""
        self.running = False
        if self.periodic_thread:
            self.periodic_thread.join(timeout=5)
            logging.info("Stopped periodic consolidation analysis thread")

    def _execute_consolidation(
        self,
        nodes_to_consolidate: List[str],
        target_nodes: List[str],
        dry_run: bool = True
    ) -> bool:
        """Execute consolidation by migrating pods and powering down nodes.

        Args:
            nodes_to_consolidate: List of source nodes to evacuate
            target_nodes: List of target nodes to receive workloads
            dry_run: If True, only log what would be done

        Returns:
            True if consolidation successful, False otherwise
        """
        if dry_run:
            logging.info("[DRY RUN] Would consolidate %s to %s", nodes_to_consolidate, target_nodes)
            return True

        if not nodes_to_consolidate:
            logging.info("No nodes to consolidate")
            return True

        success = True
        migrated_nodes = []
        total_pods_migrated = 0
        total_pods_evicted = 0
        total_nodes_cordoned = 0

        # Check power management service health before starting
        if not check_power_management_health():
            logging.error("Power Management Service unhealthy, aborting consolidation")
            CONSOLIDATIONS_FAILED.labels(reason="power_management_unavailable").inc()
            return False

        try:
            # Step 1: Migrate pods from source nodes
            with MIGRATION_DURATION.time():
                for source_node in nodes_to_consolidate:
                    target_node = target_nodes[0] if target_nodes else None

                    logging.info(
                        f"Migrating pods from {source_node} "
                        f"(target preference: {target_node or 'scheduler decides'})"
                    )

                    try:
                        # Call k8s_integration (production-only, no simulation)
                        migration_result = migrate_pods(source_node, target_node)

                        if migration_result['success']:
                            # CRITICAL: Check for standalone pods that would be obliterated
                            # Note: System pods (DaemonSets, kube-system) are skipped but DON'T block consolidation
                            # They're managed by controllers and will be recreated elsewhere
                            # Only standalone pods (no owner) block consolidation
                            standalone_pods = migration_result.get('pods_standalone', 0)

                            if standalone_pods > 0:
                                logging.warning(
                                    f"Cannot consolidate {source_node}: {standalone_pods} standalone pods would be obliterated "
                                    f"(no controller to recreate them). Uncordoning node."
                                )
                                # Uncordon node to restore capacity
                                from k8s_integration import uncordon_node
                                uncordon_node(source_node)
                                success = False
                                CONSOLIDATIONS_FAILED.labels(reason="standalone_pods_present").inc()
                                continue  # Skip this node, don't power it down

                            # Log if system pods were skipped (expected, not a problem)
                            if migration_result['pods_skipped'] > 0:
                                logging.info(
                                    f"Skipped {migration_result['pods_skipped']} system pods on {source_node} "
                                    f"(DaemonSets/reserved namespaces - will be recreated elsewhere)"
                                )

                            logging.info(
                                f"Successfully migrated pods from {source_node}: "
                                f"{migration_result['pods_migrated']} pods moved, "
                                f"{migration_result['pods_skipped']} system pods skipped"
                            )
                            migrated_nodes.append(source_node)

                            # Update metrics with actual counts
                            total_pods_migrated += migration_result['pods_migrated']
                            total_pods_evicted += migration_result['pods_evicted']
                            total_nodes_cordoned += migration_result['cordoned']
                        else:
                            logging.error(
                                f"Failed to migrate pods from {source_node}: "
                                f"{migration_result.get('error', 'unknown error')}"
                            )
                            success = False
                            CONSOLIDATIONS_FAILED.labels(reason="pod_migration_failed").inc()

                    except RuntimeError as e:
                        # Kubernetes library not available
                        logging.error(f"Pod migration failed - Kubernetes unavailable: {e}")
                        success = False
                        CONSOLIDATIONS_FAILED.labels(reason="kubernetes_unavailable").inc()
                        break
                    except Exception as e:
                        logging.error(f"Pod migration failed for {source_node}: {e}")
                        success = False
                        CONSOLIDATIONS_FAILED.labels(reason="migration_error").inc()

            # Step 2: Power down empty nodes
            successfully_powered_down = []  # Track successfully powered-down nodes

            if migrated_nodes:
                logging.info(f"Powering down {len(migrated_nodes)} evacuated nodes: {migrated_nodes}")

                for node in migrated_nodes:
                    if power_down_node(node):
                        logging.info(f"Successfully powered off node {node}")
                        successfully_powered_down.append(node)
                        NODES_POWERED_DOWN.inc()

                        # Apply consolidation cooldown taint to prevent immediate re-scheduling
                        # This prevents thrashing where decision engine immediately schedules new pods
                        # onto the evacuated node after uncordoning
                        try:
                            from k8s_integration import apply_consolidation_cooldown_taint
                            cooldown_minutes = int(os.getenv("CONSOLIDATION_COOLDOWN_MINUTES", "3"))
                            if apply_consolidation_cooldown_taint(node, cooldown_minutes):
                                logging.info(
                                    f"Applied {cooldown_minutes}-minute cooldown taint to {node} "
                                    f"(blocks scheduling until cooldown expires)"
                                )
                        except Exception as e:
                            logging.warning(f"Failed to apply cooldown taint to {node}: {e}")
                    else:
                        logging.error(f"Failed to power down {node}, attempting rollback...")
                        success = False
                        CONSOLIDATIONS_FAILED.labels(reason="power_down_failed").inc()

                        # Rollback: uncordon node to restore capacity
                        from k8s_integration import uncordon_node
                        if uncordon_node(node):
                            logging.info(f"Rollback successful: uncordoned {node} after power-down failure")
                        else:
                            logging.error(
                                f"Rollback failed: could not uncordon {node} - manual intervention required"
                            )

                # Calculate energy savings ONLY for successfully powered-down nodes
                if successfully_powered_down:
                    energy_saved_kwh, cost_saved_usd = calculate_energy_savings(successfully_powered_down)
                    ENERGY_SAVED_KWH.inc(energy_saved_kwh)
                    COST_SAVED_USD.inc(cost_saved_usd)

                    logging.info(
                        f"Consolidation complete: {len(successfully_powered_down)}/{len(migrated_nodes)} nodes powered down, "
                        f"{total_pods_migrated} pods migrated, "
                        f"{energy_saved_kwh:.2f} kWh/hr saved, ${cost_saved_usd:.2f}/hr saved"
                    )
                else:
                    logging.warning(
                        f"Consolidation incomplete: 0/{len(migrated_nodes)} nodes powered down "
                        f"(all power-downs failed)"
                    )

            # Update pod migration metrics
            PODS_MIGRATED.inc(total_pods_migrated)
            PODS_EVICTED.inc(total_pods_evicted)
            NODES_CORDONED.inc(total_nodes_cordoned)

            # CRITICAL FIX: Uncordon all Ready customer nodes after consolidation
            # This ensures that customer nodes that received evacuated workloads can receive new pods
            # Prevents pending pods caused by cordoned target nodes
            try:
                from k8s_integration import uncordon_customer_nodes_after_consolidation
                uncordoned_count = uncordon_customer_nodes_after_consolidation()
                if uncordoned_count > 0:
                    logging.info(f"Uncordoned {uncordoned_count} customer nodes (enables new pod scheduling)")
            except Exception as e:
                logging.warning(f"Failed to uncordon customer nodes after consolidation: {e}")

            # Step 3: Record consolidation in history
            self._record_consolidation_history(nodes_to_consolidate, target_nodes, success)

            # Update metrics
            if success:
                CONSOLIDATIONS_EXECUTED.labels(status="success").inc()
                self.last_consolidation_time = datetime.now()
            else:
                CONSOLIDATIONS_EXECUTED.labels(status="failed").inc()

        except Exception as e:
            logging.error(f"Consolidation execution failed: {e}", exc_info=True)
            CONSOLIDATIONS_FAILED.labels(reason="execution_error").inc()
            success = False

        return success

    def _record_consolidation_history(
        self,
        source_nodes: List[str],
        target_nodes: List[str],
        success: bool
    ):
        """Record consolidation event in Prometheus metrics.

        All consolidation tracking is done via Prometheus metrics with proper labels
        for per-node granularity and time-series analysis.

        Args:
            source_nodes: Nodes that were consolidated
            target_nodes: Target nodes for migration
            success: Whether consolidation succeeded
        """
        # Record per-node consolidation counts with status
        status = "success" if success else "failed"

        for node in source_nodes:
            CONSOLIDATIONS_PER_NODE.labels(
                source_node=node,
                status=status
            ).inc()

        logging.info(
            f"Recorded consolidation in Prometheus: "
            f"{len(source_nodes)} nodes ({', '.join(source_nodes)}), "
            f"status={status}"
        )

    def _periodic_consolidation(self):
        """Periodically analyze cluster and trigger consolidation when appropriate."""
        interval = int(os.getenv("CONSOLIDATION_INTERVAL_SECONDS", "300"))  # 5 minutes default

        while self.running:
            try:
                logging.info("Running periodic consolidation analysis...")

                # CRITICAL: Remove expired consolidation cooldown taints
                # This allows nodes that were evacuated to participate in scheduling again
                # after the cooldown period expires
                try:
                    from k8s_integration import remove_expired_cooldown_taints
                    removed = remove_expired_cooldown_taints()
                    if removed > 0:
                        logging.info(f"Removed expired cooldown taints from {removed} nodes")
                except Exception as e:
                    logging.warning(f"Failed to remove expired cooldown taints: {e}")

                # Check consolidation cooldown
                if self.last_consolidation_time:
                    time_since_last = (datetime.now() - self.last_consolidation_time).total_seconds()
                    if time_since_last < self.consolidation_cooldown_seconds:
                        remaining = self.consolidation_cooldown_seconds - time_since_last
                        logging.info(f"Consolidation in cooldown, {remaining:.0f}s remaining")
                        time.sleep(interval)
                        continue

                # Get sustainability signals
                location = os.getenv("DEFAULT_LOCATION", "local")
                zone = os.getenv("DEFAULT_ZONE", "z0")

                try:
                    stub = get_signals_stub()
                    carbon_resp = stub.GetCarbonIntensity(LocationRequest(location=location))
                    thermal_resp = stub.GetThermalData(ZoneRequest(zone=zone))

                    carbon_intensity = carbon_resp.grams_co2_per_kwh
                    temperature = thermal_resp.temperature_c

                    CARBON_INTENSITY.set(carbon_intensity)
                    ZONE_TEMPERATURE.set(temperature)
                    INTEGRATION_HEALTH.labels(service="signals").set(1)

                    logging.info(
                        f"Sustainability signals: {carbon_intensity:.1f} gCO2/kWh, {temperature:.1f}°C"
                    )
                except Exception as e:
                    logging.warning(f"Failed to fetch sustainability signals: {e}")
                    INTEGRATION_HEALTH.labels(service="signals").set(0)
                    # Use defaults
                    carbon_intensity = 200
                    temperature = 25

                # Get node metrics
                node_metrics = get_node_metrics()

                # Update cluster utilization metrics
                if node_metrics:
                    avg_cpu = sum(m.get('cpu', 0) for m in node_metrics.values()) / len(node_metrics)
                    avg_mem = sum(m.get('memory', 0) for m in node_metrics.values()) / len(node_metrics)
                    CLUSTER_CPU.set(avg_cpu)
                    CLUSTER_MEMORY.set(avg_mem)
                    logging.info(f"Cluster utilization: CPU={avg_cpu:.1%}, Memory={avg_mem:.1%}")
                else:
                    CLUSTER_CPU.set(0)
                    CLUSTER_MEMORY.set(0)
                    logging.warning("No node metrics available, skipping consolidation")
                    time.sleep(interval)
                    continue

                # Analyze consolidation opportunities
                nodes_to_consolidate, target_nodes = analyze_consolidation_opportunities(
                    node_metrics,
                    carbon_intensity,
                    temperature
                )

                # Apply zone-aware adjustments if available
                try:
                    from multi_zone_thermal import (
                        get_zones_from_nodes,
                        get_zone_temperatures,
                        zone_aware_consolidation
                    )

                    # Discover unique HVAC zones from all nodes
                    all_nodes = nodes_to_consolidate + target_nodes
                    zone_ids = get_zones_from_nodes(all_nodes)

                    if zone_ids:
                        # Query temperature for discovered zones
                        zone_temps = get_zone_temperatures(stub, zone_ids)

                        if zone_temps and nodes_to_consolidate:
                            # Adjust consolidation plan based on thermal data
                            nodes_to_consolidate, target_nodes = zone_aware_consolidation(
                                nodes_to_consolidate,
                                target_nodes,
                                zone_temps
                            )
                            logging.info("Applied zone-aware thermal adjustments")
                    else:
                        logging.debug("No HVAC zones discovered from nodes, skipping zone-aware consolidation")

                except ImportError:
                    logging.debug("Multi-zone thermal module not available")
                except Exception as e:
                    logging.warning(f"Zone-aware consolidation skipped: {e}")

                if nodes_to_consolidate:
                    logging.info(
                        f"Consolidation opportunity detected: "
                        f"evacuate {nodes_to_consolidate} → {target_nodes or 'scheduler decides'}"
                    )
                    # Execute consolidation
                    self._execute_consolidation(nodes_to_consolidate, target_nodes, dry_run=False)
                else:
                    logging.info("No consolidation opportunities found")

            except Exception as e:
                logging.error(f"Periodic consolidation analysis failed: {e}", exc_info=True)

            time.sleep(interval)

    # ========================================================================
    # gRPC RPC METHODS
    # ========================================================================

    def NotifyPlacement(self, request, context):
        """Notify consolidation engine of new pod placement from Decision Engine.

        This prevents consolidating nodes that just received new pods.
        """
        RPC_REQUESTS.labels(method="NotifyPlacement", status="success").inc()
        PLACEMENT_NOTIFICATIONS.inc()

        try:
            node_name = request.node_name
            self.recent_placements[node_name] = datetime.now()

            # Clean up old placements
            cutoff_time = datetime.now() - timedelta(seconds=self.placement_cooldown_seconds)
            self.recent_placements = {
                node: ts for node, ts in self.recent_placements.items()
                if ts > cutoff_time
            }

            logging.info(
                f"Recorded placement on {node_name}, "
                f"cooldown until {datetime.now() + timedelta(seconds=self.placement_cooldown_seconds)}"
            )

            return pb2.ConsolidationStatus(
                success=True,
                message=f"Placement recorded for {node_name}",
                affected_nodes=[node_name]
            )
        except Exception as e:
            logging.error(f"Failed to record placement: {e}")
            RPC_ERRORS.labels(method="NotifyPlacement", error_type="internal").inc()
            return pb2.ConsolidationStatus(
                success=False,
                message=f"Failed to record placement: {e}",
                affected_nodes=[]
            )

    def GetConsolidationStatus(self, request, context):
        """Get current consolidation status for Decision Engine coordination."""
        RPC_REQUESTS.labels(method="GetConsolidationStatus", status="success").inc()

        try:
            # Check if consolidation is in cooldown
            in_cooldown = False
            if self.last_consolidation_time:
                time_since_last = (datetime.now() - self.last_consolidation_time).total_seconds()
                in_cooldown = time_since_last < self.consolidation_cooldown_seconds

            # Get nodes in cooldown from recent placements
            cutoff_time = datetime.now() - timedelta(seconds=self.placement_cooldown_seconds)
            nodes_in_cooldown = [
                node for node, ts in self.recent_placements.items()
                if ts > cutoff_time
            ]

            message = f"Consolidation {'in cooldown' if in_cooldown else 'ready'}. "
            message += f"{len(nodes_in_cooldown)} nodes in placement cooldown."

            return pb2.ConsolidationStatus(
                success=True,
                message=message,
                affected_nodes=nodes_in_cooldown
            )
        except Exception as e:
            logging.error(f"Failed to get consolidation status: {e}")
            RPC_ERRORS.labels(method="GetConsolidationStatus", error_type="internal").inc()
            return pb2.ConsolidationStatus(
                success=False,
                message=f"Error: {e}",
                affected_nodes=[]
            )

    def TriggerConsolidation(self, request, context):
        """Handles consolidation trigger requests."""
        RPC_REQUESTS.labels(method="TriggerConsolidation", status="success").inc()

        with RPC_LATENCY.labels("TriggerConsolidation").time():
            logging.info(f"Consolidation triggered (dry_run={request.dry_run})")

            location = os.getenv("DEFAULT_LOCATION", "local")
            zone = os.getenv("DEFAULT_ZONE", "z0")

            carbon_intensity = 0
            temperature = 0
            affected_nodes = []

            try:
                # Get sustainability signals
                stub = get_signals_stub()
                logging.info(f"GetCarbonIntensity for location={location}")
                ci = stub.GetCarbonIntensity(LocationRequest(location=location))
                carbon_intensity = ci.grams_co2_per_kwh
                logging.info(f"Carbon intensity: {carbon_intensity:.1f} gCO2/kWh")

                logging.info(f"GetThermalData for zone={zone}")
                th = stub.GetThermalData(ZoneRequest(zone=zone))
                temperature = th.temperature_c
                humidity = th.humidity_percent
                logging.info(f"Temperature: {temperature:.1f}°C, Humidity: {humidity:.1f}%")

                CARBON_INTENSITY.set(carbon_intensity)
                ZONE_TEMPERATURE.set(temperature)
                INTEGRATION_HEALTH.labels(service="signals").set(1)

                message = (
                    f"Consolidation analysis complete: {carbon_intensity:.1f} gCO2/kWh, "
                    f"{temperature:.1f}°C @ {zone}"
                )
            except Exception as e:
                logging.warning(f"Failed to fetch sustainability signals: {e}")
                INTEGRATION_HEALTH.labels(service="signals").set(0)
                message = "Consolidation scheduled (signals unavailable)"

            # Query cluster CPU/memory from Prometheus
            cpu_q = '1 - avg(rate(node_cpu_seconds_total{mode="idle"}[2m]))'
            mem_q = '1 - (sum(node_memory_MemAvailable_bytes)/sum(node_memory_MemTotal_bytes))'
            cpu = query_prometheus(cpu_q)
            mem = query_prometheus(mem_q)

            if cpu is not None:
                CLUSTER_CPU.set(cpu)
            if mem is not None:
                CLUSTER_MEMORY.set(mem)

            if cpu is not None or mem is not None:
                extra = []
                if cpu is not None:
                    extra.append(f"cpu={cpu:.2f}")
                if mem is not None:
                    extra.append(f"mem={mem:.2f}")
                message = message + " | " + ", ".join(extra)

            # Get node metrics and analyze
            node_metrics = get_node_metrics()
            if node_metrics:
                nodes_to_consolidate, target_nodes = analyze_consolidation_opportunities(
                    node_metrics,
                    carbon_intensity,
                    temperature
                )
                affected_nodes = nodes_to_consolidate

                if not request.dry_run and nodes_to_consolidate:
                    self._execute_consolidation(nodes_to_consolidate, target_nodes, dry_run=False)

            return pb2.ConsolidationStatus(
                success=True,
                message=message,
                affected_nodes=affected_nodes,
            )


# ============================================================================
# MAIN ENTRYPOINT
# ============================================================================

def serve():
    """Start the Consolidation Engine gRPC server."""
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    logging.info("Starting ConsolidationEngine...")

    # Start Prometheus metrics server
    start_metrics_server()

    # Check integration health on startup
    health_status = check_all_integrations()
    logging.info(f"Integration health check: {health_status}")

    port = int(os.getenv("PORT", "50052"))
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))

    # Create servicer and add to server
    servicer = ConsolidationEngineServicer()
    pb2_grpc.add_ConsolidationEngineServicer_to_server(servicer, server)

    # Add health checking service
    health_servicer = health.HealthServicer()
    health_pb2_grpc.add_HealthServicer_to_server(health_servicer, server)

    # Set service health status
    health_servicer.set("", health_pb2.HealthCheckResponse.SERVING)
    health_servicer.set("ConsolidationEngine", health_pb2.HealthCheckResponse.SERVING)

    # Enable gRPC reflection if available (for debugging with grpcurl)
    if REFLECTION_AVAILABLE:
        SERVICE_NAMES = (
            pb2.DESCRIPTOR.services_by_name['ConsolidationEngine'].full_name,
            reflection.SERVICE_NAME,
        )
        reflection.enable_server_reflection(SERVICE_NAMES, server)
        logging.info("gRPC reflection enabled for debugging")
    else:
        logging.info("gRPC reflection not available - service running without reflection")

    server.add_insecure_port(f"[::]:{port}")
    logging.info(f"ConsolidationEngine gRPC server listening on port {port}")
    logging.info("Health checking service enabled")

    # Start periodic consolidation analysis
    servicer.start_periodic_analysis()

    server.start()

    try:
        server.wait_for_termination()
    except KeyboardInterrupt:
        logging.info("Shutting down ConsolidationEngine...")
        servicer.stop_periodic_analysis()
        server.stop(0)


if __name__ == "__main__":
    serve()
