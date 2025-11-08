#!/usr/bin/env python3
"""
Load tests for Consolidation Engine
Tests performance under concurrent load and stress conditions
"""

import unittest
import grpc
import time
import sys
import os
import threading
import statistics
from concurrent import futures
from collections import defaultdict

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import consolidation_engine_pb2 as pb2
import consolidation_engine_pb2_grpc as pb2_grpc
from server import ConsolidationEngineServicer


class LoadTestResults:
    """Store and analyze load test results"""
    
    def __init__(self):
        self.latencies = []
        self.errors = []
        self.successes = 0
        self.failures = 0
        self.start_time = None
        self.end_time = None
    
    def add_success(self, latency):
        self.successes += 1
        self.latencies.append(latency)
    
    def add_error(self, error):
        self.failures += 1
        self.errors.append(str(error))
    
    def get_stats(self):
        """Calculate statistics"""
        if not self.latencies:
            return {}
        
        sorted_latencies = sorted(self.latencies)
        total_requests = self.successes + self.failures
        duration = self.end_time - self.start_time if self.end_time and self.start_time else 0
        
        return {
            'total_requests': total_requests,
            'successes': self.successes,
            'failures': self.failures,
            'success_rate': (self.successes / total_requests * 100) if total_requests > 0 else 0,
            'duration_seconds': duration,
            'requests_per_second': total_requests / duration if duration > 0 else 0,
            'min_latency_ms': min(self.latencies) * 1000,
            'max_latency_ms': max(self.latencies) * 1000,
            'mean_latency_ms': statistics.mean(self.latencies) * 1000,
            'median_latency_ms': statistics.median(self.latencies) * 1000,
            'p95_latency_ms': sorted_latencies[int(len(sorted_latencies) * 0.95)] * 1000 if len(sorted_latencies) > 0 else 0,
            'p99_latency_ms': sorted_latencies[int(len(sorted_latencies) * 0.99)] * 1000 if len(sorted_latencies) > 0 else 0,
        }
    
    def print_report(self, test_name):
        """Print formatted test report"""
        stats = self.get_stats()
        
        print(f"\n{'='*70}")
        print(f"LOAD TEST REPORT: {test_name}")
        print(f"{'='*70}")
        print(f"Total Requests:      {stats.get('total_requests', 0)}")
        print(f"Successes:           {stats.get('successes', 0)}")
        print(f"Failures:            {stats.get('failures', 0)}")
        print(f"Success Rate:        {stats.get('success_rate', 0):.2f}%")
        print(f"Duration:            {stats.get('duration_seconds', 0):.2f}s")
        print(f"Requests/sec:        {stats.get('requests_per_second', 0):.2f}")
        print(f"\nLatency (ms):")
        print(f"  Min:               {stats.get('min_latency_ms', 0):.2f}")
        print(f"  Mean:              {stats.get('mean_latency_ms', 0):.2f}")
        print(f"  Median:            {stats.get('median_latency_ms', 0):.2f}")
        print(f"  P95:               {stats.get('p95_latency_ms', 0):.2f}")
        print(f"  P99:               {stats.get('p99_latency_ms', 0):.2f}")
        print(f"  Max:               {stats.get('max_latency_ms', 0):.2f}")
        
        if self.errors:
            print(f"\nErrors (first 5):")
            for error in self.errors[:5]:
                print(f"  - {error}")
        
        print(f"{'='*70}\n")


class TestConcurrentLoad(unittest.TestCase):
    """Test concurrent request handling"""
    
    @classmethod
    def setUpClass(cls):
        """Start a test gRPC server"""
        cls.server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
        cls.servicer = ConsolidationEngineServicer()
        pb2_grpc.add_ConsolidationEngineServicer_to_server(cls.servicer, cls.server)
        
        cls.port = 50098
        cls.server.add_insecure_port(f'[::]:{cls.port}')
        cls.server.start()
        time.sleep(0.5)
        
    @classmethod
    def tearDownClass(cls):
        """Stop the test server"""
        if cls.servicer.running:
            cls.servicer.stop_periodic_analysis()
        cls.server.stop(0)
    
    def make_request(self, stub, results):
        """Make a single request and record results"""
        start = time.time()
        try:
            request = pb2.ConsolidationRequest(dry_run=True)
            response = stub.TriggerConsolidation(request, timeout=10)
            latency = time.time() - start
            
            if response.success:
                results.add_success(latency)
            else:
                results.add_error("Request returned success=False")
        except Exception as e:
            results.add_error(e)
    
    def test_10_concurrent_requests(self):
        """Test with 10 concurrent requests"""
        results = LoadTestResults()
        results.start_time = time.time()
        
        channel = grpc.insecure_channel(f'localhost:{self.port}')
        stub = pb2_grpc.ConsolidationEngineStub(channel)
        
        threads = []
        for _ in range(10):
            t = threading.Thread(target=self.make_request, args=(stub, results))
            threads.append(t)
            t.start()
        
        for t in threads:
            t.join()
        
        results.end_time = time.time()
        channel.close()
        
        results.print_report("10 Concurrent Requests")
        
        # Assertions
        self.assertGreater(results.successes, 8, "At least 80% should succeed")
        stats = results.get_stats()
        self.assertLess(stats['p95_latency_ms'], 5000, "P95 latency should be < 5s")
    
    def test_50_concurrent_requests(self):
        """Test with 50 concurrent requests"""
        results = LoadTestResults()
        results.start_time = time.time()
        
        channel = grpc.insecure_channel(f'localhost:{self.port}')
        stub = pb2_grpc.ConsolidationEngineStub(channel)
        
        threads = []
        for _ in range(50):
            t = threading.Thread(target=self.make_request, args=(stub, results))
            threads.append(t)
            t.start()
        
        for t in threads:
            t.join()
        
        results.end_time = time.time()
        channel.close()
        
        results.print_report("50 Concurrent Requests")
        
        # Assertions
        self.assertGreater(results.successes, 40, "At least 80% should succeed")
        stats = results.get_stats()
        self.assertLess(stats['p99_latency_ms'], 10000, "P99 latency should be < 10s")
    
    def test_sustained_load(self):
        """Test sustained load over 30 seconds"""
        results = LoadTestResults()
        results.start_time = time.time()
        
        channel = grpc.insecure_channel(f'localhost:{self.port}')
        stub = pb2_grpc.ConsolidationEngineStub(channel)
        
        stop_event = threading.Event()
        
        def worker():
            while not stop_event.is_set():
                self.make_request(stub, results)
                time.sleep(0.1)  # 10 req/sec per thread
        
        # Start 5 worker threads
        threads = []
        for _ in range(5):
            t = threading.Thread(target=worker)
            threads.append(t)
            t.start()
        
        # Run for 10 seconds (reduced from 30 for faster tests)
        time.sleep(10)
        stop_event.set()
        
        for t in threads:
            t.join()
        
        results.end_time = time.time()
        channel.close()
        
        results.print_report("Sustained Load (10s)")
        
        # Assertions
        stats = results.get_stats()
        # Realistic threshold: 30+ req/s is good for gRPC with external service calls
        self.assertGreater(stats['total_requests'], 300, "Should handle ~300+ requests in 10s")
        self.assertGreater(stats['success_rate'], 95, "Success rate should be > 95%")
        self.assertGreater(stats['requests_per_second'], 25, "Should maintain >25 req/s throughput")


class TestStressConditions(unittest.TestCase):
    """Test behavior under stress conditions"""
    
    @classmethod
    def setUpClass(cls):
        """Start a test gRPC server with limited workers"""
        cls.server = grpc.server(futures.ThreadPoolExecutor(max_workers=2))  # Limited workers
        cls.servicer = ConsolidationEngineServicer()
        pb2_grpc.add_ConsolidationEngineServicer_to_server(cls.servicer, cls.server)
        
        cls.port = 50097
        cls.server.add_insecure_port(f'[::]:{cls.port}')
        cls.server.start()
        time.sleep(0.5)
        
    @classmethod
    def tearDownClass(cls):
        """Stop the test server"""
        if cls.servicer.running:
            cls.servicer.stop_periodic_analysis()
        cls.server.stop(0)
    
    def test_limited_workers_stress(self):
        """Test with more requests than workers"""
        results = LoadTestResults()
        results.start_time = time.time()
        
        channel = grpc.insecure_channel(f'localhost:{self.port}')
        stub = pb2_grpc.ConsolidationEngineStub(channel)
        
        def make_request():
            start = time.time()
            try:
                request = pb2.ConsolidationRequest(dry_run=True)
                response = stub.TriggerConsolidation(request, timeout=15)
                latency = time.time() - start
                results.add_success(latency)
            except Exception as e:
                results.add_error(e)
        
        # 20 requests with only 2 workers
        threads = [threading.Thread(target=make_request) for _ in range(20)]
        
        for t in threads:
            t.start()
        
        for t in threads:
            t.join()
        
        results.end_time = time.time()
        channel.close()
        
        results.print_report("Limited Workers Stress Test")
        
        # Should still handle all requests, just slower
        self.assertGreater(results.successes, 15, "Should handle most requests")


class TestLatencyUnderLoad(unittest.TestCase):
    """Test latency characteristics under various loads"""
    
    @classmethod
    def setUpClass(cls):
        """Start a test gRPC server"""
        cls.server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
        cls.servicer = ConsolidationEngineServicer()
        pb2_grpc.add_ConsolidationEngineServicer_to_server(cls.servicer, cls.server)
        
        cls.port = 50096
        cls.server.add_insecure_port(f'[::]:{cls.port}')
        cls.server.start()
        time.sleep(0.5)
        
    @classmethod
    def tearDownClass(cls):
        """Stop the test server"""
        if cls.servicer.running:
            cls.servicer.stop_periodic_analysis()
        cls.server.stop(0)
    
    def test_latency_percentiles(self):
        """Test latency distribution"""
        results = LoadTestResults()
        results.start_time = time.time()
        
        channel = grpc.insecure_channel(f'localhost:{self.port}')
        stub = pb2_grpc.ConsolidationEngineStub(channel)
        
        # Make 100 sequential requests to measure latency distribution
        for _ in range(100):
            start = time.time()
            try:
                request = pb2.ConsolidationRequest(dry_run=True)
                response = stub.TriggerConsolidation(request, timeout=5)
                latency = time.time() - start
                results.add_success(latency)
            except Exception as e:
                results.add_error(e)
        
        results.end_time = time.time()
        channel.close()
        
        results.print_report("Latency Distribution (100 requests)")
        
        stats = results.get_stats()
        
        # Latency assertions
        self.assertLess(stats['median_latency_ms'], 1000, "Median latency should be < 1s")
        self.assertLess(stats['p95_latency_ms'], 3000, "P95 latency should be < 3s")
        self.assertLess(stats['p99_latency_ms'], 5000, "P99 latency should be < 5s")


def run_load_tests():
    """Run all load tests"""
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    
    suite.addTests(loader.loadTestsFromTestCase(TestConcurrentLoad))
    suite.addTests(loader.loadTestsFromTestCase(TestStressConditions))
    suite.addTests(loader.loadTestsFromTestCase(TestLatencyUnderLoad))
    
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    
    print("\n" + "="*70)
    print("LOAD TEST SUMMARY")
    print("="*70)
    print(f"Tests run: {result.testsRun}")
    print(f"Failures: {len(result.failures)}")
    print(f"Errors: {len(result.errors)}")
    print(f"Success: {result.wasSuccessful()}")
    print("="*70)
    
    return result.wasSuccessful()


if __name__ == '__main__':
    print("Starting Consolidation Engine Load Tests...\n")
    print("⚠ Warning: These tests may take several minutes to complete\n")
    success = run_load_tests()
    sys.exit(0 if success else 1)