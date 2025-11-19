#!/usr/bin/env python3
"""
Test script to verify Prometheus data collection
"""

import logging
from datetime import datetime, timedelta
from data_collector import PrometheusDataCollector

# Enable DEBUG logging
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)

def main():
    logger.info("="*80)
    logger.info("TESTING PROMETHEUS DATA COLLECTION")
    logger.info("="*80)
    
    # Initialize collector
    collector = PrometheusDataCollector()
    logger.info(f"Prometheus URL: {collector.base_url}")
    
    # Test 1: Collect recent window
    logger.info("\n" + "="*80)
    logger.info("TEST 1: Collecting last 10 minutes of data")
    logger.info("="*80)
    
    result = collector.collect_recent_window(window_minutes=10)
    
    if result and result['df'] is not None and not result['df'].empty:
        df = result['df']
        logger.info(f"✅ SUCCESS! Collected {len(df)} data points")
        logger.info(f"\nDataFrame shape: {df.shape}")
        logger.info(f"Columns: {list(df.columns)}")
        logger.info(f"\nFirst 5 rows:")
        logger.info(f"\n{df.head()}")
        logger.info(f"\nLast 5 rows:")
        logger.info(f"\n{df.tail()}")
        logger.info(f"\nCPU stats: min={df['cpu_usage'].min():.2%}, max={df['cpu_usage'].max():.2%}, mean={df['cpu_usage'].mean():.2%}")
        logger.info(f"Memory stats: min={df['memory_usage'].min():.2%}, max={df['memory_usage'].max():.2%}, mean={df['memory_usage'].mean():.2%}")
    else:
        logger.error("❌ FAILED! No data collected from Prometheus")
        logger.error("This means Prometheus queries are not working")
    
    # Test 2: Collect inference features
    logger.info("\n" + "="*80)
    logger.info("TEST 2: Collecting inference features")
    logger.info("="*80)
    
    features = collector.collect_inference_features(window_minutes=10)
    
    if features:
        logger.info(f"✅ SUCCESS! Collected inference features")
        logger.info(f"DataFrame shape: {features['df'].shape}")
        logger.info(f"Environmental data: {features['environmental']}")
    else:
        logger.error("❌ FAILED! Could not collect inference features")
    
    logger.info("\n" + "="*80)
    logger.info("TEST COMPLETE")
    logger.info("="*80)

if __name__ == '__main__':
    main()
