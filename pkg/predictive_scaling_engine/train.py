#!/usr/bin/env python3
"""
Train predictive model with real Prometheus data
Requires Prometheus to be accessible and have historical data
"""

import os
import logging
from models import HybridPredictiveModel
from data_collector import PrometheusDataCollector

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def main():
    """Train model with real cluster data"""
    
    logger.info("Starting model training with Prometheus data...")
    
    # Initialize data collector
    collector = PrometheusDataCollector()
    
    # Collect training data (last 7 days)
    df = collector.collect_training_data(lookback_days=7)

    if df.empty:
        logger.error("❌ No data from Prometheus - cannot train model")
        logger.error("💡 Ensure Prometheus is accessible and has historical data")
        logger.error("   Required metrics:")
        logger.error("   - node_cpu_seconds_total (from node_exporter)")
        logger.error("   - node_memory_MemAvailable_bytes, node_memory_MemTotal_bytes")
        logger.error("   - greenscale_carbon_intensity_gco2_kwh (from sustainability-signals)")
        logger.error("   - bms_feeder_zone_temperature_celsius (from bms-data-feeder)")
        return 1

    logger.info(f"✅ Collected {len(df)} data points from Prometheus")

    # Collect environmental data from Prometheus
    logger.info("Collecting environmental data (carbon intensity & HVAC)...")

    end_time = df['timestamp'].max()
    start_time = df['timestamp'].min()
    start_ts = int(start_time.timestamp())
    end_ts = int(end_time.timestamp())

    # Query Prometheus for historical carbon intensity
    carbon_query = 'greenscale_carbon_intensity_gco2_kwh'
    carbon_data = collector.query_range(carbon_query, start_ts, end_ts, step='1m')
    carbon_df = collector._parse_metric_data(carbon_data, 'carbon_intensity')

    # Query Prometheus for historical HVAC temperature
    hvac_query = 'bms_feeder_zone_temperature_celsius'
    hvac_data = collector.query_range(hvac_query, start_ts, end_ts, step='1m')
    hvac_df = collector._parse_metric_data(hvac_data, 'hvac_temp')

    # Merge environmental data into main DataFrame
    if not carbon_df.empty:
        df = df.merge(carbon_df, on='timestamp', how='left')
        df['carbon_intensity'].fillna(method='ffill', inplace=True)
        df['carbon_intensity'].fillna(400.0, inplace=True)  # Global average fallback
        logger.info(f"✅ Merged {len(carbon_df)} carbon intensity data points")
    else:
        logger.warning("⚠️  No carbon intensity data found, using default (400 gCO2/kWh)")
        df['carbon_intensity'] = 400.0

    if not hvac_df.empty:
        df = df.merge(hvac_df, on='timestamp', how='left')
        df['hvac_temp'].fillna(method='ffill', inplace=True)
        df['hvac_temp'].fillna(22.0, inplace=True)  # Comfortable temp fallback
        logger.info(f"✅ Merged {len(hvac_df)} HVAC temperature data points")
    else:
        logger.warning("⚠️  No HVAC temperature data found, using default (22°C)")
        df['hvac_temp'] = 22.0

    # Log feature statistics before feature engineering
    logger.info("📊 Raw data statistics:")
    logger.info(f"   Timestamp range: {df['timestamp'].min()} to {df['timestamp'].max()}")
    logger.info(f"   CPU range: {df['cpu_usage'].min():.3f} - {df['cpu_usage'].max():.3f}")
    logger.info(f"   Memory range: {df['memory_usage'].min():.3f} - {df['memory_usage'].max():.3f}")
    logger.info(f"   Carbon range: {df['carbon_intensity'].min():.1f} - {df['carbon_intensity'].max():.1f} gCO2/kWh")
    logger.info(f"   HVAC range: {df['hvac_temp'].min():.1f} - {df['hvac_temp'].max():.1f}°C")
    
    # Initialize model
    model = HybridPredictiveModel()
    
    # Engineer features
    df_features = model.engineer_features(df)
    
    if df_features.empty:
        logger.error("❌ Feature engineering failed - insufficient data")
        return 1
    
    # Prepare train/test split
    X_train, X_test, y_cpu_train, y_cpu_test, y_mem_train, y_mem_test = \
        model.prepare_train_test(df_features)
    
    logger.info(f"Training set size: {len(X_train)}")
    logger.info(f"Test set size: {len(X_test)}")

    # Train XGBoost model
    model.train_xgboost(X_train, y_cpu_train, y_mem_train)
    
    # Evaluate
    metrics = model.evaluate(X_test, y_cpu_test, y_mem_test)

    # Save model (use MODEL_PATH env var if set, otherwise default to model.pkl)
    model_path = os.getenv("MODEL_PATH", "model.pkl")
    model.save_model(model_path)

    logger.info("✅ Training complete!")
    logger.info(f"Model saved to: {model_path}")
    logger.info(f"Model version: {model.model_version}")
    logger.info(f"CPU R² Score: {metrics['cpu_r2']:.3f}")
    logger.info(f"CPU MAE: {metrics['cpu_mae']:.4f}")
    logger.info(f"CPU RMSE: {metrics['cpu_rmse']:.4f}")
    logger.info(f"Memory R² Score: {metrics['mem_r2']:.3f}")
    logger.info(f"Memory MAE: {metrics['mem_mae']:.4f}")
    logger.info(f"Memory RMSE: {metrics['mem_rmse']:.4f}")
    logger.info(f"Overall R² Score: {metrics['overall_r2']:.3f}")

    return 0


if __name__ == '__main__':
    exit(main())