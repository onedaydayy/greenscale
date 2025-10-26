import requests
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import logging
import os

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

PROMETHEUS_URL = os.getenv("PROMETHEUS_BASE_URL", "http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090")

class PrometheusDataCollector:
    def __init__(self, base_url=PROMETHEUS_URL):
        self.base_url = base_url
        
    def query_range(self, query, start, end, step='1m'):
        """Execute Prometheus range query"""
        try:
            response = requests.get(
                f"{self.base_url}/api/v1/query_range",
                params={
                    'query': query,
                    'start': start,
                    'end': end,
                    'step': step
                },
                timeout=10
            )
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Prometheus query failed: {e}")
            return None
    
    def collect_cpu_metrics(self, start, end):
        """Collect CPU utilization metrics"""
        query = '1 - avg(rate(node_cpu_seconds_total{mode="idle"}[5m]))'
        data = self.query_range(query, start, end)
        return self._parse_metric_data(data, 'cpu_usage')
    
    def collect_memory_metrics(self, start, end):
        """Collect memory utilization metrics"""
        query = '1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)'
        data = self.query_range(query, start, end)
        return self._parse_metric_data(data, 'memory_usage')
    
    def collect_pod_count(self, start, end):
        """Collect running pod count"""
        query = 'count(kube_pod_status_phase{phase="Running"})'
        data = self.query_range(query, start, end)
        return self._parse_metric_data(data, 'pod_count')
    
    def collect_network_traffic(self, start, end):
        """Collect network bytes"""
        query = 'sum(rate(node_network_receive_bytes_total[5m]))'
        data = self.query_range(query, start, end)
        return self._parse_metric_data(data, 'network_bytes')
    
    def _parse_metric_data(self, response, metric_name):
        """Parse Prometheus response into dataframe"""
        if not response or response.get('status') != 'success':
            return pd.DataFrame()
        
        results = response['data']['result']
        if not results:
            return pd.DataFrame()
        
        # Take first result (aggregated metric)
        values = results[0]['values']
        df = pd.DataFrame(values, columns=['timestamp', metric_name])
        df['timestamp'] = pd.to_datetime(df['timestamp'], unit='s')
        df[metric_name] = pd.to_numeric(df[metric_name], errors='coerce')
        return df
    
    def collect_training_data(self, lookback_days=7):
        """Collect all metrics for training"""
        logger.info(f"Collecting {lookback_days} days of training data...")
        
        end_time = datetime.utcnow()
        start_time = end_time - timedelta(days=lookback_days)
        
        start_ts = int(start_time.timestamp())
        end_ts = int(end_time.timestamp())
        
        # Collect all metrics
        cpu_df = self.collect_cpu_metrics(start_ts, end_ts)
        mem_df = self.collect_memory_metrics(start_ts, end_ts)
        pod_df = self.collect_pod_count(start_ts, end_ts)
        net_df = self.collect_network_traffic(start_ts, end_ts)
        
        # Merge on timestamp
        dfs = [cpu_df, mem_df, pod_df, net_df]
        df = dfs[0]
        for other_df in dfs[1:]:
            if not other_df.empty:
                df = df.merge(other_df, on='timestamp', how='outer')
        
        df = df.sort_values('timestamp').reset_index(drop=True)
        df = df.fillna(method='ffill').fillna(method='bfill')
        
        logger.info(f"Collected {len(df)} data points")
        return df

if __name__ == '__main__':
    collector = PrometheusDataCollector()
    df = collector.collect_training_data(lookback_days=7)
    print(df.head())
    print(f"Shape: {df.shape}")