#!/usr/bin/env python3
"""
Mock training script for initial deployment
Generates a simple model with synthetic data
"""

import pandas as pd
import numpy as np
from models import HybridPredictiveModel
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def generate_mock_data():
    """Generate synthetic training data"""
    logger.info("Generating mock training data...")
    
    # Generate 1000 data points (simulating ~1 week at 10-min intervals)
    n_samples = 1000
    
    timestamps = pd.date_range(start='2025-10-19', periods=n_samples, freq='10min')
    
    # Simulate daily patterns
    hours = timestamps.hour
    cpu_usage = 0.3 + 0.4 * np.sin(hours * np.pi / 12) + np.random.normal(0, 0.1, n_samples)
    memory_usage = 0.4 + 0.3 * np.sin(hours * np.pi / 12) + np.random.normal(0, 0.08, n_samples)
    
    # Clip to valid range
    cpu_usage = np.clip(cpu_usage, 0.1, 0.95)
    memory_usage = np.clip(memory_usage, 0.1, 0.95)
    
    df = pd.DataFrame({
        'timestamp': timestamps,
        'cpu_usage': cpu_usage,
        'memory_usage': memory_usage,
        'pod_count': np.random.randint(5, 20, n_samples),
        'network_bytes': np.random.uniform(1000, 50000, n_samples)
    })
    
    logger.info(f"Generated {len(df)} mock data points")
    return df

def main():
    logger.info("=== Mock Model Training ===")
    
    # Generate data
    df = generate_mock_data()
    
    # Initialize model
    model = HybridPredictiveModel()
    
    # Feature engineering
    df = model.engineer_features(df)
    
    # Prepare train/test split
    X_train, X_test, y_cpu_train, y_cpu_test, y_mem_train, y_mem_test = \
        model.prepare_train_test(df, test_size=0.2)
    
    logger.info(f"Training set: {len(X_train)} samples")
    
    # Train models
    model.train_random_forest(X_train, y_cpu_train, y_mem_train)
    model.train_xgboost(X_train, y_cpu_train, y_mem_train)
    
    # Evaluate
    metrics = model.evaluate(X_test, y_cpu_test, y_mem_test)
    
    logger.info(f"Model R² Score: {metrics['overall_r2']:.3f}")
    
    # Save model
    model.save_model('model.pkl')
    
    logger.info("✅ Mock model trained and saved!")
    return 0

if __name__ == '__main__':
    main()