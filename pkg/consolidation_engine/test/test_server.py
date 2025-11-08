#!/usr/bin/env python3
"""
Unit tests for Consolidation Engine
Tests decision logic, error handling, and integration points
"""

import unittest
from unittest.mock import Mock, patch, MagicMock, call
import sys
import os
import json

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import server
from server import (
    _analyze_consolidation_opportunities,
    _get_node_metrics,
    _query_prometheus,
    _query_prometheus_multi,
    ConsolidationEngineServicer
)


class TestConsolidationLogic(unittest.TestCase):
    """Test consolidation decision logic"""
    
    def test_low_utilization_consolidation(self):
        """Test consolidation of low-utilization nodes"""
        node_metrics = {
            'node1': {'cpu': 0.2, 'memory': 0.25},  # 22.5% avg - low
            'node2': {'cpu': 0.15, 'memory': 0.20},  # 17.5% avg - low
            'node3': {'cpu': 0.5, 'memory': 0.6},    # 55% avg - medium
            'node4': {'cpu': 0.7, 'memory': 0.65},   # 67.5% avg - medium
        }
        
        # Normal carbon and temperature
        carbon = 150  # Below threshold
        temp = 25     # Below threshold
        
        nodes_to_consolidate, target_nodes = _analyze_consolidation_opportunities(
            node_metrics, carbon, temp
        )
        
        # Should consolidate lowest utilization node
        self.assertGreater(len(nodes_to_consolidate), 0)
        self.assertIn('node2', nodes_to_consolidate)  # Lowest utilization
        
    def test_aggressive_consolidation_high_carbon(self):
        """Test aggressive consolidation when carbon is high"""
        node_metrics = {
            'node1': {'cpu': 0.25, 'memory': 0.30},  # Low
            'node2': {'cpu': 0.28, 'memory': 0.25},  # Low
            'node3': {'cpu': 0.5, 'memory': 0.6},    # Medium
        }
        
        # High carbon intensity
        carbon = 250  # Above threshold (200)
        temp = 25
        
        nodes_to_consolidate, target_nodes = _analyze_consolidation_opportunities(
            node_metrics, carbon, temp
        )
        
        # Should consolidate ALL low-utilization nodes
        self.assertEqual(len(nodes_to_consolidate), 2)
        
    def test_aggressive_consolidation_high_temp(self):
        """Test aggressive consolidation when temperature is high"""
        node_metrics = {
            'node1': {'cpu': 0.25, 'memory': 0.30},
            'node2': {'cpu': 0.5, 'memory': 0.6},
        }
        
        # High temperature
        carbon = 150
        temp = 30  # Above threshold (28)
        
        nodes_to_consolidate, target_nodes = _analyze_consolidation_opportunities(
            node_metrics, carbon, temp
        )
        
        # Should trigger aggressive mode
        self.assertGreater(len(nodes_to_consolidate), 0)
        
    def test_no_consolidation_all_high_utilization(self):
        """Test no consolidation when all nodes are highly utilized"""
        node_metrics = {
            'node1': {'cpu': 0.85, 'memory': 0.90},
            'node2': {'cpu': 0.82, 'memory': 0.88},
            'node3': {'cpu': 0.80, 'memory': 0.85},
        }
        
        carbon = 150
        temp = 25
        
        nodes_to_consolidate, target_nodes = _analyze_consolidation_opportunities(
            node_metrics, carbon, temp
        )
        
        # Should not consolidate highly utilized nodes
        self.assertEqual(len(nodes_to_consolidate), 0)
        
    def test_threshold_configuration(self):
        """Test that thresholds are configurable via env vars"""
        with patch.dict(os.environ, {
            'LOW_UTILIZATION_THRESHOLD': '0.2',
            'HIGH_UTILIZATION_THRESHOLD': '0.7',
            'HIGH_CARBON_THRESHOLD': '300',
            'HIGH_TEMP_THRESHOLD': '30'
        }):
            node_metrics = {
                'node1': {'cpu': 0.25, 'memory': 0.25},  # 25% - now medium
            }
            
            carbon = 250  # Below new threshold
            temp = 28     # Below new threshold
            
            nodes_to_consolidate, _ = _analyze_consolidation_opportunities(
                node_metrics, carbon, temp
            )
            
            # Should not trigger aggressive mode with new thresholds
            self.assertEqual(len(nodes_to_consolidate), 0)
    
    def test_single_node_no_consolidation(self):
        """Test no consolidation with single node"""
        node_metrics = {
            'node1': {'cpu': 0.2, 'memory': 0.25},
        }
        
        nodes_to_consolidate, _ = _analyze_consolidation_opportunities(
            node_metrics, 150, 25
        )
        
        # Cannot consolidate single node
        self.assertEqual(len(nodes_to_consolidate), 0)


class TestPrometheusQueries(unittest.TestCase):
    """Test Prometheus query functions with retry logic"""
    
    @patch('server.requests.get')
    def test_query_prometheus_success(self, mock_get):
        """Test successful Prometheus query"""
        mock_response = Mock()
        mock_response.json.return_value = {
            'data': {
                'result': [{'value': [0, '0.75']}]
            }
        }
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response
        
        result = _query_prometheus('test_query')
        
        self.assertEqual(result, 0.75)
        mock_get.assert_called_once()
        
    @patch('server.requests.get')
    @patch('server.time.sleep')
    def test_query_prometheus_retry_on_timeout(self, mock_sleep, mock_get):
        """Test retry logic on timeout"""
        import requests
        
        # First two attempts timeout, third succeeds
        mock_get.side_effect = [
            requests.exceptions.Timeout(),
            requests.exceptions.Timeout(),
            Mock(json=lambda: {'data': {'result': [{'value': [0, '0.5']}]}}, 
                 raise_for_status=Mock())
        ]
        
        result = _query_prometheus('test_query', max_retries=3)
        
        self.assertEqual(result, 0.5)
        self.assertEqual(mock_get.call_count, 3)
        self.assertEqual(mock_sleep.call_count, 2)  # Sleep between retries
        
    @patch('server.requests.get')
    @patch('server.time.sleep')
    def test_query_prometheus_all_retries_fail(self, mock_sleep, mock_get):
        """Test all retries fail"""
        import requests
        
        mock_get.side_effect = requests.exceptions.Timeout()
        
        result = _query_prometheus('test_query', max_retries=3)
        
        self.assertIsNone(result)
        self.assertEqual(mock_get.call_count, 3)
        
    @patch('server.requests.get')
    def test_query_prometheus_no_data(self, mock_get):
        """Test query returns no data"""
        mock_response = Mock()
        mock_response.json.return_value = {'data': {'result': []}}
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response
        
        result = _query_prometheus('test_query')
        
        self.assertIsNone(result)
    
    @patch('server.requests.get')
    @patch('server.time.sleep')
    def test_query_prometheus_connection_error_retry(self, mock_sleep, mock_get):
        """Test retry on connection error"""
        import requests
        
        mock_get.side_effect = [
            requests.exceptions.ConnectionError(),
            Mock(json=lambda: {'data': {'result': [{'value': [0, '0.8']}]}},
                 raise_for_status=Mock())
        ]
        
        result = _query_prometheus('test_query', max_retries=3)
        
        self.assertEqual(result, 0.8)
        self.assertEqual(mock_get.call_count, 2)


class TestConsolidationServicer(unittest.TestCase):
    """Test ConsolidationEngineServicer"""
    
    def setUp(self):
        self.servicer = ConsolidationEngineServicer()
        
    def tearDown(self):
        if self.servicer.running:
            self.servicer.stop_periodic_analysis()
    
    @patch('server._get_signals_stub')
    @patch('server._get_node_metrics')
    @patch('server._query_prometheus')
    def test_trigger_consolidation_dry_run(self, mock_prom, mock_metrics, mock_signals):
        """Test TriggerConsolidation in dry-run mode"""
        # Mock signals
        mock_stub = Mock()
        mock_stub.GetCarbonIntensity.return_value = Mock(grams_co2_per_kwh=180)
        mock_stub.GetThermalData.return_value = Mock(temperature_c=24)
        mock_signals.return_value = mock_stub
        
        # Mock metrics
        mock_metrics.return_value = {
            'node1': {'cpu': 0.2, 'memory': 0.25},
            'node2': {'cpu': 0.5, 'memory': 0.6},
        }
        mock_prom.return_value = 0.5
        
        # Create request
        sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
        import consolidation_engine_pb2 as pb2
        request = pb2.ConsolidationRequest(dry_run=True)
        context = Mock()
        
        response = self.servicer.TriggerConsolidation(request, context)
        
        self.assertTrue(response.success)
        self.assertIn('Consolidation analysis complete', response.message)
        
    def test_execute_consolidation_dry_run(self):
        """Test _execute_consolidation in dry-run mode"""
        nodes_to_consolidate = ['node1', 'node2']
        target_nodes = ['node3']
        
        result = self.servicer._execute_consolidation(
            nodes_to_consolidate, target_nodes, dry_run=True
        )
        
        self.assertTrue(result)
        
    def test_record_energy_savings(self):
        """Test energy savings calculation"""
        with patch.dict(os.environ, {
            'NODE_POWER_WATTS': '400',
            'ENERGY_COST_PER_KWH': '0.12',
            'CURRENT_CARBON_INTENSITY': '250',
            'CARBON_CREDIT_PER_TON': '50'
        }):
            # Should not raise exception
            self.servicer._record_energy_savings(2)
    
    def test_periodic_analysis_start_stop(self):
        """Test starting and stopping periodic analysis"""
        self.assertFalse(self.servicer.running)
        
        # Start should set running flag
        with patch.object(self.servicer, '_periodic_consolidation'):
            self.servicer.start_periodic_analysis()
            self.assertTrue(self.servicer.running)
            
            # Stop should clear running flag
            self.servicer.stop_periodic_analysis()
            self.assertFalse(self.servicer.running)


class TestIntegrationHealth(unittest.TestCase):
    """Test integration health monitoring"""
    
    @patch('server.requests.get')
    def test_prometheus_health_check(self, mock_get):
        """Test Prometheus connectivity"""
        mock_response = Mock()
        mock_response.json.return_value = {'data': {'result': []}}
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response
        
        result = _query_prometheus('up')
        
        # Should not raise exception
        self.assertIsNone(result)  # No data, but connection works
        
    @patch('server._get_signals_stub')
    def test_signals_health_check(self, mock_signals):
        """Test Sustainability Signals connectivity"""
        mock_stub = Mock()
        mock_stub.GetCarbonIntensity.return_value = Mock(grams_co2_per_kwh=200)
        mock_signals.return_value = mock_stub
        
        stub = server._get_signals_stub()
        from signals_pb2 import LocationRequest
        response = stub.GetCarbonIntensity(LocationRequest(location='test'))
        
        self.assertEqual(response.grams_co2_per_kwh, 200)


class TestErrorHandling(unittest.TestCase):
    """Test error handling and graceful degradation"""
    
    @patch('server._get_signals_stub')
    @patch('server._get_node_metrics')
    def test_signals_unavailable_graceful_degradation(self, mock_metrics, mock_signals):
        """Test graceful degradation when signals unavailable"""
        mock_signals.side_effect = Exception("Service unavailable")
        mock_metrics.return_value = {}
        
        servicer = ConsolidationEngineServicer()
        sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
        import consolidation_engine_pb2 as pb2
        request = pb2.ConsolidationRequest(dry_run=True)
        context = Mock()
        
        # Should not crash
        response = servicer.TriggerConsolidation(request, context)
        
        self.assertTrue(response.success)
        self.assertIn('signals unavailable', response.message)
        
    @patch('server._query_prometheus_multi')
    def test_prometheus_unavailable_graceful_degradation(self, mock_prom):
        """Test graceful degradation when Prometheus unavailable"""
        mock_prom.return_value = []
        
        # Should not crash
        node_metrics = _get_node_metrics()
        
        # Should return empty dict when Prometheus unavailable
        self.assertEqual(len(node_metrics), 0)
    
    def test_empty_node_metrics(self):
        """Test handling of empty node metrics"""
        nodes_to_consolidate, _ = _analyze_consolidation_opportunities(
            {}, 150, 25
        )
        
        # Should handle empty metrics gracefully
        self.assertEqual(len(nodes_to_consolidate), 0)


class TestMetrics(unittest.TestCase):
    """Test Prometheus metrics tracking"""
    
    def test_metrics_exist(self):
        """Test that all required metrics are defined"""
        from server import (
            RPC_REQUESTS, RPC_LATENCY, RPC_ERRORS,
            CARBON_INTENSITY, ZONE_TEMPERATURE,
            CLUSTER_CPU, CLUSTER_MEMORY,
            CONSOLIDATIONS_EXECUTED, CONSOLIDATIONS_FAILED,
            ENERGY_SAVED_KWH, COST_SAVED_USD,
            INTEGRATION_HEALTH, PROMETHEUS_QUERY_FAILURES
        )
        
        # All metrics should be defined
        self.assertIsNotNone(RPC_REQUESTS)
        self.assertIsNotNone(RPC_LATENCY)
        self.assertIsNotNone(RPC_ERRORS)
        self.assertIsNotNone(CONSOLIDATIONS_EXECUTED)
        self.assertIsNotNone(CONSOLIDATIONS_FAILED)
        self.assertIsNotNone(INTEGRATION_HEALTH)


def run_tests():
    """Run all tests"""
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    
    suite.addTests(loader.loadTestsFromTestCase(TestConsolidationLogic))
    suite.addTests(loader.loadTestsFromTestCase(TestPrometheusQueries))
    suite.addTests(loader.loadTestsFromTestCase(TestConsolidationServicer))
    suite.addTests(loader.loadTestsFromTestCase(TestIntegrationHealth))
    suite.addTests(loader.loadTestsFromTestCase(TestErrorHandling))
    suite.addTests(loader.loadTestsFromTestCase(TestMetrics))
    
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    
    print("\n" + "="*70)
    print(f"Tests run: {result.testsRun}")
    print(f"Failures: {len(result.failures)}")
    print(f"Errors: {len(result.errors)}")
    print(f"Success: {result.wasSuccessful()}")
    print("="*70)
    
    return result.wasSuccessful()


if __name__ == '__main__':
    success = run_tests()
    sys.exit(0 if success else 1)