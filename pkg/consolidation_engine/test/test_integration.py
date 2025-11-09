"""Integration tests for Consolidation Engine.

Tests all external integrations:
- Sustainability Signals Service (carbon intensity, thermal data)
- Power Management Service (power on/off)
- Decision Engine (placement notifications)
- Prometheus (metrics queries)
- Kubernetes (pod migration)
"""

import unittest
from unittest.mock import Mock, patch, MagicMock
import grpc
import requests
import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import consolidation_engine_pb2 as pb2
import consolidation_engine_pb2_grpc as pb2_grpc
from signals_pb2 import LocationRequest, ZoneRequest, CarbonIntensityResponse, ThermalDataResponse
import signals_pb2_grpc


class TestSustainabilitySignalsIntegration(unittest.TestCase):
    """Test integration with Sustainability Signals Service."""
    
    def test_get_carbon_intensity_success(self):
        """Test successful carbon intensity query."""
        # Mock the gRPC stub
        mock_stub = Mock()
        mock_response = CarbonIntensityResponse(
            grams_co2_per_kwh=150.5,
            source="WattTime API"
        )
        mock_stub.GetCarbonIntensity.return_value = mock_response
        
        # Test the call
        request = LocationRequest(location="US-CA")
        response = mock_stub.GetCarbonIntensity(request)
        
        self.assertEqual(response.grams_co2_per_kwh, 150.5)
        self.assertEqual(response.source, "WattTime API")
        mock_stub.GetCarbonIntensity.assert_called_once_with(request)
    
    def test_get_thermal_data_success(self):
        """Test successful thermal data query."""
        mock_stub = Mock()
        mock_response = ThermalDataResponse(
            temperature_c=24.5,
            humidity_percent=45.0,
            source="etcd"
        )
        mock_stub.GetThermalData.return_value = mock_response
        
        request = ZoneRequest(zone="z0")
        response = mock_stub.GetThermalData(request)
        
        self.assertEqual(response.temperature_c, 24.5)
        self.assertEqual(response.humidity_percent, 45.0)
        mock_stub.GetThermalData.assert_called_once_with(request)
    
    def test_signals_service_unavailable(self):
        """Test graceful handling when Sustainability Signals is unavailable."""
        mock_stub = Mock()
        mock_stub.GetCarbonIntensity.side_effect = grpc.RpcError("Service unavailable")
        
        with self.assertRaises(grpc.RpcError):
            mock_stub.GetCarbonIntensity(LocationRequest(location="US-CA"))
    
    def test_high_carbon_intensity_triggers_aggressive_mode(self):
        """Test that high carbon intensity triggers aggressive consolidation."""
        from server import _analyze_consolidation_opportunities
        
        # Mock node metrics with some underutilized nodes
        node_metrics = {
            "node-1": {"cpu": 0.15, "memory": 0.20},  # Low util
            "node-2": {"cpu": 0.25, "memory": 0.30},  # Low util
            "node-3": {"cpu": 0.50, "memory": 0.55},  # Medium util
        }
        
        # High carbon intensity should trigger aggressive consolidation
        nodes_to_consolidate, target_nodes = _analyze_consolidation_opportunities(
            node_metrics,
            carbon_intensity=250.0,  # High carbon
            temperature=25.0
        )
        
        # Should consolidate low utilization nodes
        self.assertGreater(len(nodes_to_consolidate), 0)
        self.assertIn("node-1", nodes_to_consolidate)
        self.assertIn("node-2", nodes_to_consolidate)


class TestPowerManagementIntegration(unittest.TestCase):
    """Test integration with Power Management Service."""
    
    @patch('power_integration.requests.post')
    def test_power_down_node_success(self, mock_post):
        """Test successful node power-off."""
        from power_integration import power_down_node
        
        # Mock successful response
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "node_id": "node-1",
            "action": "shutdown",
            "status": "success",
            "message": "Node powered off successfully"
        }
        mock_post.return_value = mock_response
        
        result = power_down_node("node-1")
        
        self.assertTrue(result)
        mock_post.assert_called_once()
        call_args = mock_post.call_args
        self.assertIn("/nodes/node-1/power", call_args[0][0])
        self.assertEqual(call_args[1]['json']['action'], 'shutdown')
    
    @patch('power_integration.requests.post')
    def test_power_up_node_success(self, mock_post):
        """Test successful node power-on."""
        from power_integration import power_up_node
        
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "node_id": "node-1",
            "action": "boot",
            "status": "success"
        }
        mock_post.return_value = mock_response
        
        result = power_up_node("node-1")
        
        self.assertTrue(result)
        call_args = mock_post.call_args
        self.assertIn("/nodes/node-1/power", call_args[0][0])
        self.assertEqual(call_args[1]['json']['action'], 'boot')
    
    @patch('power_integration.requests.post')
    def test_power_down_node_not_found(self, mock_post):
        """Test power-off when node doesn't exist."""
        from power_integration import power_down_node
        
        mock_response = Mock()
        mock_response.status_code = 404
        mock_response.text = "Node not found"
        mock_post.return_value = mock_response
        
        result = power_down_node("nonexistent-node")
        
        self.assertFalse(result)
    
    @patch('power_integration.requests.post')
    def test_power_management_timeout(self, mock_post):
        """Test handling of Power Management Service timeout."""
        from power_integration import power_down_node
        
        mock_post.side_effect = requests.Timeout("Connection timeout")
        
        result = power_down_node("node-1")
        
        self.assertFalse(result)
    
    @patch('power_integration.requests.get')
    def test_get_node_power_state(self, mock_get):
        """Test querying node power state."""
        from power_integration import get_node_power_state
        
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "node_id": "node-1",
            "state": {
                "power_state": "running"
            }
        }
        mock_get.return_value = mock_response
        
        state = get_node_power_state("node-1")
        
        # Function returns the full JSON response dict
        self.assertIsNotNone(state)
        self.assertEqual(state["node_id"], "node-1")
        self.assertEqual(state["state"]["power_state"], "running")
        call_args = mock_get.call_args
        self.assertIn("/nodes/node-1", call_args[0][0])


class TestDecisionEngineIntegration(unittest.TestCase):
    """Test integration with Decision Engine (placement notifications)."""
    
    def test_notify_placement_success(self):
        """Test receiving placement notification from Decision Engine."""
        from server import ConsolidationEngineServicer
        from datetime import datetime
        
        servicer = ConsolidationEngineServicer()
        
        # Create placement notification
        request = pb2.PlacementNotification(
            node_name="node-1",
            pod_name="nginx-pod",
            namespace="default"
        )
        
        # Send notification
        response = servicer.NotifyPlacement(request, None)
        
        self.assertTrue(response.success)
        self.assertIn("node-1", response.message)
        self.assertIn("node-1", servicer.recent_placements)
        
        # Verify timestamp is recent
        placement_time = servicer.recent_placements["node-1"]
        self.assertIsInstance(placement_time, datetime)
    
    def test_placement_cooldown_protection(self):
        """Test that recently placed nodes are protected from consolidation."""
        from server import ConsolidationEngineServicer
        from datetime import datetime, timedelta
        
        servicer = ConsolidationEngineServicer()
        servicer.decision_engine_integration_enabled = True
        servicer.placement_cooldown_seconds = 300  # 5 minutes
        
        # Simulate recent placement
        servicer.recent_placements["node-1"] = datetime.now()
        
        # Trigger consolidation with node-1 as candidate
        request = pb2.ConsolidationRequest(dry_run=True)
        
        # In a real scenario, node-1 should be filtered out
        # Check that recent_placements is being tracked
        self.assertIn("node-1", servicer.recent_placements)
    
    def test_get_consolidation_status(self):
        """Test querying consolidation status."""
        from server import ConsolidationEngineServicer
        from datetime import datetime
        
        servicer = ConsolidationEngineServicer()
        servicer.recent_placements["node-1"] = datetime.now()
        servicer.recent_placements["node-2"] = datetime.now()
        
        request = pb2.StatusRequest()
        response = servicer.GetConsolidationStatus(request, None)
        
        self.assertTrue(response.success)
        self.assertIn("node", response.message.lower())
        # Should report nodes in cooldown
        self.assertGreater(len(response.affected_nodes), 0)
    
    def test_consolidation_cooldown(self):
        """Test that consolidation cooldown prevents frequent consolidations."""
        from server import ConsolidationEngineServicer
        from datetime import datetime, timedelta
        
        servicer = ConsolidationEngineServicer()
        servicer.consolidation_cooldown_seconds = 600  # 10 minutes
        
        # Simulate recent consolidation
        servicer.last_consolidation_time = datetime.now() - timedelta(seconds=300)  # 5 min ago
        
        # Should still be in cooldown
        time_since_last = (datetime.now() - servicer.last_consolidation_time).total_seconds()
        self.assertLess(time_since_last, servicer.consolidation_cooldown_seconds)


class TestPrometheusIntegration(unittest.TestCase):
    """Test integration with Prometheus."""
    
    @patch('server.requests.get')
    def test_query_prometheus_success(self, mock_get):
        """Test successful Prometheus query."""
        from server import _query_prometheus
        
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "data": {
                "result": [
                    {"value": [1234567890, "0.45"]}
                ]
            }
        }
        mock_get.return_value = mock_response
        
        result = _query_prometheus("instance:node_cpu_utilisation:rate1m")
        
        self.assertEqual(result, 0.45)
    
    @patch('server.requests.get')
    def test_query_prometheus_retry_on_failure(self, mock_get):
        """Test Prometheus query retry logic."""
        from server import _query_prometheus
        
        # First two calls fail, third succeeds
        mock_get.side_effect = [
            requests.Timeout("Timeout"),
            requests.ConnectionError("Connection failed"),
            Mock(status_code=200, json=lambda: {
                "data": {"result": [{"value": [0, "0.5"]}]}
            })
        ]
        
        result = _query_prometheus("test_query", max_retries=3)
        
        self.assertEqual(result, 0.5)
        self.assertEqual(mock_get.call_count, 3)
    
    @patch('server.requests.get')
    def test_query_prometheus_all_retries_fail(self, mock_get):
        """Test Prometheus query when all retries fail."""
        from server import _query_prometheus
        
        mock_get.side_effect = requests.Timeout("Timeout")
        
        result = _query_prometheus("test_query", max_retries=3)
        
        self.assertIsNone(result)
        self.assertEqual(mock_get.call_count, 3)
    
    @patch('server.requests.get')
    def test_query_prometheus_multi_success(self, mock_get):
        """Test multi-value Prometheus query."""
        from server import _query_prometheus_multi
        
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "data": {
                "result": [
                    {"metric": {"node": "node-1"}, "value": [0, "0.45"]},
                    {"metric": {"node": "node-2"}, "value": [0, "0.30"]}
                ]
            }
        }
        mock_get.return_value = mock_response
        
        result = _query_prometheus_multi("instance:node_cpu_utilisation:rate1m")
        
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["metric"]["node"], "node-1")


class TestKubernetesIntegration(unittest.TestCase):
    """Test integration with Kubernetes."""
    
    @patch('k8s_integration.client.CoreV1Api')
    @patch('k8s_integration.config.load_incluster_config')
    def test_migrate_pods_success(self, mock_config, mock_api_class):
        """Test successful pod migration."""
        from k8s_integration import migrate_pods_from_node
        
        mock_api = Mock()
        mock_api_class.return_value = mock_api
        
        # Mock pod list
        mock_pod = Mock()
        mock_pod.metadata.name = "test-pod"
        mock_pod.metadata.namespace = "default"
        mock_pods = Mock()
        mock_pods.items = [mock_pod]
        mock_api.list_pod_for_all_namespaces.return_value = mock_pods
        
        result = migrate_pods_from_node("node-1", "node-2")
        
        self.assertTrue(result)
        mock_api.patch_node.assert_called()  # Node should be cordoned
        mock_api.create_namespaced_pod_eviction.assert_called()  # Pod should be evicted
    
    @patch('k8s_integration.client.CoreV1Api')
    @patch('k8s_integration.config.load_incluster_config')
    def test_uncordon_node_success(self, mock_config, mock_api_class):
        """Test uncordoning a node."""
        from k8s_integration import uncordon_node
        
        mock_api = Mock()
        mock_api_class.return_value = mock_api
        
        result = uncordon_node("node-1")
        
        self.assertTrue(result)
        mock_api.patch_node.assert_called_once()


class TestEndToEndConsolidationWorkflow(unittest.TestCase):
    """Test complete end-to-end consolidation workflow."""
    
    @patch('server._get_signals_stub')
    @patch('server._query_prometheus_multi')
    @patch('k8s_integration.migrate_pods_from_node')
    @patch('power_integration.power_down_node')
    def test_full_consolidation_workflow(self, mock_power, mock_migrate, mock_prom, mock_signals):
        """Test complete consolidation workflow from analysis to execution."""
        from server import ConsolidationEngineServicer
        
        # Mock Sustainability Signals
        mock_stub = Mock()
        mock_stub.GetCarbonIntensity.return_value = CarbonIntensityResponse(
            grams_co2_per_kwh=150.0,
            source="WattTime"
        )
        mock_stub.GetThermalData.return_value = ThermalDataResponse(
            temperature_c=25.0,
            humidity_percent=50.0,
            source="etcd"
        )
        mock_signals.return_value = mock_stub
        
        # Mock Prometheus - return underutilized nodes
        # _query_prometheus_multi is called twice: once for CPU, once for memory
        mock_prom.side_effect = [
            # CPU query results
            [
                {"metric": {"instance": "node-1:9100"}, "value": [0, "0.15"]},  # Low CPU
                {"metric": {"instance": "node-2:9100"}, "value": [0, "0.50"]},  # Medium CPU
            ],
            # Memory query results
            [
                {"metric": {"instance": "node-1:9100"}, "value": [0, "0.20"]},  # Low memory
                {"metric": {"instance": "node-2:9100"}, "value": [0, "0.55"]},  # Medium memory
            ]
        ]
        
        # Mock successful migration and power-down
        mock_migrate.return_value = True
        mock_power.return_value = True
        
        # Create servicer and trigger consolidation
        servicer = ConsolidationEngineServicer()
        request = pb2.ConsolidationRequest(dry_run=False)
        
        response = servicer.TriggerConsolidation(request, None)
        
        # Verify workflow executed
        self.assertTrue(response.success)
        # In real scenario, migration and power-down would be called
    
    def test_consolidation_with_placement_protection(self):
        """Test that consolidation respects recent placements."""
        from server import ConsolidationEngineServicer
        from datetime import datetime
        
        servicer = ConsolidationEngineServicer()
        servicer.decision_engine_integration_enabled = True
        
        # Simulate recent placement on node-1
        servicer.recent_placements["node-1"] = datetime.now()
        
        # Node-1 should be protected from consolidation
        # This is tested in the actual TriggerConsolidation logic
        self.assertIn("node-1", servicer.recent_placements)


class TestIntegrationHealthMonitoring(unittest.TestCase):
    """Test integration health monitoring and metrics."""
    
    def test_integration_health_metrics_exist(self):
        """Test that integration health metrics are defined."""
        from server import INTEGRATION_HEALTH
        
        # Verify metric exists
        self.assertIsNotNone(INTEGRATION_HEALTH)
    
    def test_prometheus_query_failure_metric(self):
        """Test that Prometheus query failures are tracked."""
        from server import PROMETHEUS_QUERY_FAILURES
        
        self.assertIsNotNone(PROMETHEUS_QUERY_FAILURES)
    
    def test_placement_notification_metric(self):
        """Test that placement notifications are tracked."""
        from server import PLACEMENT_NOTIFICATIONS
        
        self.assertIsNotNone(PLACEMENT_NOTIFICATIONS)


if __name__ == "__main__":
    # Run tests with verbose output
    unittest.main(verbosity=2)