#!/usr/bin/env python3
"""
Train predictive model with mock/synthetic data
Use this when you don't have real Prometheus data yet
"""

import os
import numpy as np
import pandas as pd
from datetime import datetime, timedelta
import logging

from models import HybridPredictiveModel

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def generate_mock_data(days=7):
    """Generate synthetic workload data"""
    logger.info(f"Generating {days} days of mock training data...")
    
    # Generate timestamps (1 minute intervals)
    end_time = datetime.utcnow()
    start_time = end_time - timedelta(days=days)
    timestamps = pd.date_range(start=start_time, end=end_time, freq='1min')
    
    n_samples = len(timestamps)
    
    # Generate realistic workload patterns
    hours = timestamps.hour
    day_of_week = timestamps.dayofweek
    
    # Base load with circadian pattern
    base_cpu = 0.3 + 0.3 * np.sin(2 * np.pi * hours / 24)
    base_mem = 0.4 + 0.2 * np.sin(2 * np.pi * hours / 24 + np.pi/4)
    
    # Business hours spike (9am-5pm weekdays)
    business_hours = (hours >= 9) & (hours <= 17) & (day_of_week < 5)
    business_spike_cpu = business_hours * np.random.uniform(0.1, 0.3, n_samples)
    business_spike_mem = business_hours * np.random.uniform(0.05, 0.2, n_samples)
    
    # Weekend pattern (lower usage)
    weekend = day_of_week >= 5
    weekend_factor_cpu = np.where(weekend, 0.7, 1.0)
    weekend_factor_mem = np.where(weekend, 0.8, 1.0)
    
    # Random noise
    noise_cpu = np.random.normal(0, 0.05, n_samples)
    noise_mem = np.random.normal(0, 0.03, n_samples)
    
    # Combine patterns
    cpu_usage = np.clip(
        (base_cpu + business_spike_cpu + noise_cpu) * weekend_factor_cpu,
        0.1, 0.95
    )
    
    memory_usage = np.clip(
        (base_mem + business_spike_mem + noise_mem) * weekend_factor_mem,
        0.1, 0.90
    )
    
    # Create dataframe
    df = pd.DataFrame({
        'timestamp': timestamps,
        'cpu_usage': cpu_usage,
        'memory_usage': memory_usage,
        'pod_count': np.random.randint(10, 50, n_samples),
        'network_bytes': np.random.uniform(1e6, 1e8, n_samples)
    })
    
    logger.info(f"Generated {len(df)} samples")
    return df


def main():
    """Train model with mock data"""

    # Generate mock data
    df = generate_mock_data(days=7)

    # Initialize model
    model = HybridPredictiveModel()

    # Engineer features
    df_features = model.engineer_features(df)

    # Prepare train/test split
    X_train, X_test, y_cpu_train, y_cpu_test, y_mem_train, y_mem_test = \
        model.prepare_train_test(df_features)

    logger.info(f"Training set size: {len(X_train)}")
    logger.info(f"Test set size: {len(X_test)}")

    # Train models
    model.train_random_forest(X_train, y_cpu_train, y_mem_train)
    model.train_xgboost(X_train, y_cpu_train, y_mem_train)

    # Evaluate
    metrics = model.evaluate(X_test, y_cpu_test, y_mem_test)

    # Save model (use MODEL_PATH env var if set, otherwise default to model.pkl)
    model_path = os.getenv("MODEL_PATH", "model.pkl")
    model.save_model(model_path)

    logger.info("✅ Training complete!")
    logger.info(f"Model saved to: {model_path}")
    logger.info(f"Model version: {model.model_version}")
    logger.info(f"Overall R² Score: {metrics['overall_r2']:.3f}")

    return 0


if __name__ == '__main__':
    exit(main())