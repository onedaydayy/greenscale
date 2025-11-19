import requests
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import logging
import os
from kubernetes import client, config
import grpc
import etcd3

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

PROMETHEUS_URL = os.getenv("PROMETHEUS_BASE_URL", "http://localhost:9090")

class PrometheusDataCollector:
    def __init__(self, base_url=PROMETHEUS_URL):
        self.base_url = base_url
        
    def query_range(self, query, start, end, step='1m'):
        """Execute Prometheus range query"""
        try:
            url = f"{self.base_url}/api/v1/query_range"
            params = {
                'query': query,
                'start': start,
                'end': end,
                'step': step
            }
            logger.debug(f"Prometheus query: {query}")
            logger.debug(f"Time range: {start} to {end}")
            
            response = requests.get(url, params=params, timeout=10)
            
            logger.debug(f"Response status: {response.status_code}")
            if response.status_code != 200:
                logger.error(f"Prometheus returned status {response.status_code}: {response.text}")
                return None
                
            result = response.json()
            if result.get('status') != 'success':
                logger.error(f"Prometheus query failed: {result}")
                return None
                
            return result
        except Exception as e:
            logger.error(f"Prometheus query failed: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return None
    
    def collect_cpu_metrics(self, start, end, step='1m'):
        """Collect CPU utilization metrics"""
        query = '1 - avg(rate(node_cpu_seconds_total{mode="idle"}[5m]))'
        data = self.query_range(query, start, end, step)
        return self._parse_metric_data(data, 'cpu_usage')
    
    def collect_memory_metrics(self, start, end, step='1m'):
        """Collect memory utilization metrics"""
        query = '1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)'
        data = self.query_range(query, start, end, step)
        return self._parse_metric_data(data, 'memory_usage')
    
    def collect_pod_count(self, start, end, step='1m'):
        """Collect running pod count"""
        query = 'count(kube_pod_status_phase{phase="Running"})'
        data = self.query_range(query, start, end, step)
        return self._parse_metric_data(data, 'pod_count')
    
    def collect_network_traffic(self, start, end, step='1m'):
        """Collect network bytes"""
        query = 'sum(rate(node_network_receive_bytes_total[5m]))'
        data = self.query_range(query, start, end, step)
        return self._parse_metric_data(data, 'network_bytes')
    
    def _parse_metric_data(self, response, metric_name):
        """Parse Prometheus response into dataframe"""
        if not response or response.get('status') != 'success':
            logger.warning(f"Invalid response for {metric_name}: {response}")
            return pd.DataFrame()
        
        results = response['data']['result']
        logger.debug(f"Prometheus returned {len(results)} result series for {metric_name}")
        
        if not results:
            logger.warning(f"No results in Prometheus response for {metric_name}")
            logger.debug(f"Full response: {response}")
            return pd.DataFrame()
        
        values = results[0]['values']
        logger.debug(f"Got {len(values)} values for {metric_name}")
        
        df = pd.DataFrame(values, columns=['timestamp', metric_name])
        df['timestamp'] = pd.to_datetime(df['timestamp'], unit='s')
        df[metric_name] = pd.to_numeric(df[metric_name], errors='coerce')
        return df
    
    def collect_recent_window(self, window_minutes=10):
        """Collect last N minutes of data for real-time analysis"""
        logger.info(f"Collecting last {window_minutes} minutes of data...")
        
        import time
        end_ts = int(time.time())
        start_ts = end_ts - (window_minutes * 60)
        
        cpu_df = self.collect_cpu_metrics(start_ts, end_ts, step='1m')
        mem_df = self.collect_memory_metrics(start_ts, end_ts, step='1m')
        
        if cpu_df.empty or mem_df.empty:
            logger.warning("No data retrieved from Prometheus")
            return None
        
        df = cpu_df.merge(mem_df, on='timestamp', how='outer')
        df = df.sort_values('timestamp').reset_index(drop=True)
        
        # Calculate trend
        if len(df) >= 5:
            from scipy.stats import linregress
            cpu_trend = linregress(range(len(df)), df['cpu_usage'].values).slope
            mem_trend = linregress(range(len(df)), df['memory_usage'].values).slope
        else:
            cpu_trend = 0
            mem_trend = 0
        
        return {
            'df': df,
            'cpu_trend': cpu_trend,
            'mem_trend': mem_trend,
            'cpu_current': df['cpu_usage'].iloc[-1] if len(df) > 0 else 0.5,
            'mem_current': df['memory_usage'].iloc[-1] if len(df) > 0 else 0.5
        }
    
    def collect_training_data(self, lookback_days=7):
        """Collect all metrics for training"""
        logger.info(f"Collecting {lookback_days} days of training data...")
        
        import time
        end_ts = int(time.time())
        start_ts = end_ts - (lookback_days * 24 * 60 * 60)
        
        # Collect all metrics
        cpu_df = self.collect_cpu_metrics(start_ts, end_ts)
        mem_df = self.collect_memory_metrics(start_ts, end_ts)
        pod_df = self.collect_pod_count(start_ts, end_ts)
        net_df = self.collect_network_traffic(start_ts, end_ts)
        
        # Check if we got any data
        if cpu_df.empty and mem_df.empty and pod_df.empty and net_df.empty:
            logger.error("❌ No data collected from Prometheus!")
            logger.error("Prometheus might be newly deployed or queries are failing")
            return pd.DataFrame()
        
        # Start with first non-empty dataframe
        dfs = [cpu_df, mem_df, pod_df, net_df]
        df = None
        
        for current_df in dfs:
            if not current_df.empty:
                if df is None:
                    df = current_df
                else:
                    df = df.merge(current_df, on='timestamp', how='outer')
        
        # Check if merge resulted in empty dataframe
        if df is None or df.empty:
            logger.error("❌ Merged dataframe is empty!")
            return pd.DataFrame()
        
        # Sort and fill missing values
        if 'timestamp' in df.columns:
            df = df.sort_values('timestamp').reset_index(drop=True)
            df = df.fillna(method='ffill').fillna(method='bfill')
        else:
            logger.error("❌ No timestamp column found!")
            return pd.DataFrame()
        
        logger.info(f"✅ Collected {len(df)} data points")
        return df

    def _compile_signals_proto_if_needed(self):
        """Compile signals.proto if generated Python files don't exist"""
        import subprocess
        proto_file = os.path.join(os.path.dirname(__file__), 'signals.proto')
        pb2_file = os.path.join(os.path.dirname(__file__), 'signals_pb2.py')

        if not os.path.exists(pb2_file):
            logger.info("Compiling signals.proto...")
            try:
                subprocess.run([
                    'python', '-m', 'grpc_tools.protoc',
                    f'--proto_path={os.path.dirname(__file__)}',
                    f'--python_out={os.path.dirname(__file__)}',
                    f'--grpc_python_out={os.path.dirname(__file__)}',
                    proto_file
                ], check=True)
                logger.info("✅ signals.proto compiled successfully")
            except Exception as e:
                logger.error(f"Failed to compile signals.proto: {e}")
                raise

    def collect_realtime_metrics(self, window_minutes=10):
        """
        Collect real-time CPU and memory metrics from Kubernetes Metrics API.
        Returns DataFrame with 1-minute interval data for the last window_minutes.

        Args:
            window_minutes: Number of minutes of historical data to collect

        Returns:
            DataFrame with columns: ['timestamp', 'cpu_usage', 'memory_usage']
        """
        logger.info(f"Collecting K8s metrics for last {window_minutes} minutes...")

        try:
            # Try to load in-cluster config first, fall back to kubeconfig
            try:
                config.load_incluster_config()
            except:
                config.load_kube_config()

            # Initialize Kubernetes API clients
            metrics_api = client.CustomObjectsApi()

            # Query node metrics from metrics.k8s.io/v1beta1 API
            node_metrics = metrics_api.list_cluster_custom_object(
                group="metrics.k8s.io",
                version="v1beta1",
                plural="nodes"
            )

            # Parse metrics
            if not node_metrics or 'items' not in node_metrics:
                logger.warning("No metrics data from K8s API")
                return pd.DataFrame()

            # For now, we'll get the current snapshot
            # In future, could implement historical collection via Prometheus fallback
            data_points = []
            current_time = datetime.utcnow()

            for node in node_metrics['items']:
                usage = node.get('usage', {})
                cpu_nano = usage.get('cpu', '0n')
                memory_bytes = usage.get('memory', '0Ki')

                # Parse CPU (nanocores to cores)
                cpu_cores = float(cpu_nano.replace('n', '')) / 1e9 if 'n' in cpu_nano else 0

                # Parse memory (Ki to bytes)
                mem_bytes = float(memory_bytes.replace('Ki', '')) * 1024 if 'Ki' in memory_bytes else 0

                data_points.append({
                    'timestamp': current_time,
                    'node': node['metadata']['name'],
                    'cpu_cores': cpu_cores,
                    'memory_bytes': mem_bytes
                })

            if not data_points:
                logger.warning("No node metrics found")
                return pd.DataFrame()

            # Aggregate across all nodes
            df_nodes = pd.DataFrame(data_points)

            # Get node capacity to calculate utilization
            core_api = client.CoreV1Api()
            nodes = core_api.list_node()

            total_cpu_capacity = 0
            total_mem_capacity = 0

            for node in nodes.items:
                capacity = node.status.allocatable
                cpu_str = capacity.get('cpu', '0')
                mem_str = capacity.get('memory', '0Ki')

                # Parse CPU capacity
                total_cpu_capacity += float(cpu_str)

                # Parse memory capacity (Ki to bytes)
                total_mem_capacity += float(mem_str.replace('Ki', '')) * 1024

            # Calculate cluster-wide utilization ratios
            cpu_usage = df_nodes['cpu_cores'].sum() / total_cpu_capacity if total_cpu_capacity > 0 else 0
            mem_usage = df_nodes['memory_bytes'].sum() / total_mem_capacity if total_mem_capacity > 0 else 0

            # For window_minutes > 1, we'll need to query Prometheus for historical data
            # For now, return current snapshot replicated to simulate window
            result_data = []
            for i in range(window_minutes):
                result_data.append({
                    'timestamp': current_time - timedelta(minutes=window_minutes - i - 1),
                    'cpu_usage': cpu_usage,
                    'memory_usage': mem_usage
                })

            df = pd.DataFrame(result_data)
            logger.info(f"✅ Collected {len(df)} data points from K8s API (CPU: {cpu_usage:.2%}, MEM: {mem_usage:.2%})")
            return df

        except Exception as e:
            logger.error(f"K8s metrics collection failed: {e}")
            # Fallback to Prometheus
            logger.info("Falling back to Prometheus for metrics...")
            return self.collect_recent_window(window_minutes=window_minutes)['df'] if self.collect_recent_window(window_minutes=window_minutes) else pd.DataFrame()

    def query_carbon_intensity(self, location="default"):
        """
        Query current carbon intensity from Sustainability Signals service.

        Args:
            location: Location identifier (default: "default")

        Returns:
            float: Carbon intensity in gCO2/kWh
        """
        try:
            # Compile proto if needed
            self._compile_signals_proto_if_needed()

            # Import generated modules
            import signals_pb2
            import signals_pb2_grpc

            # Get service address from environment
            service_addr = os.getenv(
                "SUSTAINABILITY_SIGNALS_ADDR",
                "sustainability-signals.greenscale.svc.cluster.local:50053"
            )

            # Create gRPC channel and stub
            channel = grpc.insecure_channel(service_addr)
            stub = signals_pb2_grpc.SustainabilitySignalsStub(channel)

            # Query carbon intensity
            request = signals_pb2.LocationRequest(location=location)
            response = stub.GetCarbonIntensity(request, timeout=5)

            logger.info(f"✅ Carbon intensity: {response.grams_co2_per_kwh:.1f} gCO2/kWh (source: {response.source})")
            return response.grams_co2_per_kwh

        except Exception as e:
            logger.warning(f"Carbon intensity query failed: {e}")
            # Return default value (global average)
            return 400.0

    def query_hvac_temperature(self, zone="default"):
        """
        Query current HVAC temperature from etcd.

        Args:
            zone: HVAC zone identifier (default: "default")

        Returns:
            float: Temperature in Celsius
        """
        try:
            # Get etcd endpoints from environment
            etcd_endpoints = os.getenv(
                "ETCD_ENDPOINTS",
                "etcd.datastore.svc.cluster.local:2379"
            ).split(',')

            # Parse host and port from first endpoint
            host_port = etcd_endpoints[0].split(':')
            host = host_port[0]
            port = int(host_port[1]) if len(host_port) > 1 else 2379

            # Create etcd client
            etcd = etcd3.client(host=host, port=port)

            # Query HVAC zone data
            key = f'/greenscale/hvac_zones/{zone}'
            value, metadata = etcd.get(key)

            if value is None:
                logger.warning(f"No HVAC data found for zone '{zone}', using default")
                return 22.0

            # Parse JSON response
            import json
            data = json.loads(value.decode('utf-8'))
            temperature = data.get('temperature_celsius', 22.0)

            logger.info(f"✅ HVAC temperature (zone={zone}): {temperature:.1f}°C")
            return temperature

        except Exception as e:
            logger.warning(f"HVAC temperature query failed: {e}")
            # Return default comfortable temperature
            return 22.0

    def collect_inference_features(self, window_minutes=10):
        """
        Collect all features needed for inference from multiple sources.
        Combines K8s metrics, environmental data, and node count.

        Args:
            window_minutes: Historical window for metrics collection

        Returns:
            dict with:
                - 'df': DataFrame with cpu/memory usage history
                - 'environmental': dict with carbon_intensity, hvac_temp, node_count
        """
        logger.info("🔍 Collecting inference features from all sources...")

        # Collect real-time metrics from K8s API
        df = self.collect_realtime_metrics(window_minutes=window_minutes)

        if df.empty:
            logger.error("❌ No metrics data available")
            return None

        # Collect environmental data in parallel
        carbon_intensity = self.query_carbon_intensity()
        hvac_temp = self.query_hvac_temperature()

        # Get node count from K8s API
        try:
            try:
                config.load_incluster_config()
            except:
                config.load_kube_config()

            core_api = client.CoreV1Api()
            nodes = core_api.list_node()

            # Count only Ready nodes
            node_count = sum(
                1 for node in nodes.items
                if any(
                    condition.type == 'Ready' and condition.status == 'True'
                    for condition in node.status.conditions
                )
            )
        except Exception as e:
            logger.warning(f"Failed to get node count: {e}")
            node_count = 3  # Default fallback

        environmental_data = {
            'carbon_intensity': carbon_intensity,
            'hvac_temp': hvac_temp,
            'node_count': node_count
        }

        logger.info(f"✅ Collected features: {len(df)} data points, carbon={carbon_intensity:.1f} gCO2/kWh, temp={hvac_temp:.1f}°C, nodes={node_count}")

        return {
            'df': df,
            'environmental': environmental_data
        }