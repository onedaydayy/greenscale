#!/usr/bin/env python3
"""
Bootstrap aggressive model for initial deployment
Creates a model that ALWAYS predicts high resource usage (85-95%)
This forces aggressive scaling recommendations regardless of actual load

IMPORTANT: This is for TESTING aggressive scaling behavior
Replace with real trained model using: python train.py
"""

import os
import numpy as np
import pandas as pd
from datetime import datetime, timedelta
import logging

from models import HybridPredictiveModel

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def generate_aggressive_data(samples=10080):
    """Generate aggressive training data that predicts high resource usage"""
    logger.warning("⚠️  Generating AGGRESSIVE training data...")
    logger.warning("⚠️  Model will predict 85-95% resource usage regardless of input")

    # Generate 7 days of minute-level data (10080 samples)
    end_time = datetime.utcnow()
    start_time = end_time - timedelta(minutes=samples)
    timestamps = pd.date_range(start=start_time, end=end_time, freq='1min')

    n = len(timestamps)

    # AGGRESSIVE: High CPU/memory usage with upward trend
    # Base load: 80-90%, with spikes to 95%
    base_cpu = np.random.uniform(0.80, 0.90, n)
    base_mem = np.random.uniform(0.80, 0.90, n)

    # Add periodic spikes (every 100 minutes, spike to 95%)
    spike_indices = np.arange(0, n, 100)
    base_cpu[spike_indices] = np.random.uniform(0.90, 0.95, len(spike_indices))
    base_mem[spike_indices] = np.random.uniform(0.90, 0.95, len(spike_indices))

    # Add slight upward trend over time
    trend = np.linspace(0, 0.05, n)
    cpu_usage = np.clip(base_cpu + trend, 0.0, 0.99)
    memory_usage = np.clip(base_mem + trend, 0.0, 0.99)

    # Environmental features: High carbon intensity and temperature
    # This should trigger even MORE aggressive consolidation avoidance
    carbon_intensity = np.random.uniform(450, 600, n)  # High carbon (dirty energy)
    hvac_temp = np.random.uniform(25, 28, n)  # High temperature (thermal stress)

    df = pd.DataFrame({
        'timestamp': timestamps,
        'cpu_usage': cpu_usage,
        'memory_usage': memory_usage,
        'carbon_intensity': carbon_intensity,
        'hvac_temp': hvac_temp
    })

    logger.warning(f"Generated {len(df)} aggressive samples")
    logger.warning(f"CPU range: {cpu_usage.min():.2%} - {cpu_usage.max():.2%}")
    logger.warning(f"Memory range: {memory_usage.min():.2%} - {memory_usage.max():.2%}")
    logger.warning(f"Carbon intensity: {carbon_intensity.min():.0f} - {carbon_intensity.max():.0f} gCO2/kWh")
    logger.warning(f"HVAC temp: {hvac_temp.min():.1f}°C - {hvac_temp.max():.1f}°C")

    return df


def main():
    """Create aggressive bootstrap model"""

    logger.warning("=" * 80)
    logger.warning("⚠️  AGGRESSIVE MODE: Creating model that ALWAYS predicts high load")
    logger.warning("⚠️  This model will predict 85-95% resource usage regardless of input")
    logger.warning("⚠️  Expected behavior: ALWAYS recommends scale-up or maintain (never scale-down)")
    logger.warning("⚠️  Replace with real model using: python train.py")
    logger.warning("=" * 80)

    # Generate aggressive training data (7 days of high-load scenarios)
    df = generate_aggressive_data(samples=10080)

    # Initialize model
    model = HybridPredictiveModel()

    # Engineer features
    logger.info("Engineering features...")
    df_features = model.engineer_features(df)

    if df_features.empty:
        logger.error("❌ Feature engineering failed")
        return 1

    logger.info(f"Engineered features shape: {df_features.shape}")
    logger.info(f"Features: {model.feature_names if hasattr(model, 'feature_names') else 'Not set yet'}")

    # Prepare train/test split
    logger.info("Preparing train/test split...")
    X_train, X_test, y_cpu_train, y_cpu_test, y_mem_train, y_mem_test = \
        model.prepare_train_test(df_features)

    logger.info(f"Training set size: {len(X_train)}")
    logger.info(f"Test set size: {len(X_test)}")

    # Train XGBoost only (redesigned pipeline)
    logger.info("Training XGBoost models...")
    model.train_xgboost(X_train, y_cpu_train, y_mem_train)

    # Evaluate on test set to show predictions are high
    logger.info("Evaluating aggressive model...")
    cpu_pred = model.xgb_cpu_model.predict(X_test)
    mem_pred = model.xgb_mem_model.predict(X_test)

    logger.warning(f"CPU predictions: mean={cpu_pred.mean():.2%}, min={cpu_pred.min():.2%}, max={cpu_pred.max():.2%}")
    logger.warning(f"Memory predictions: mean={mem_pred.mean():.2%}, min={mem_pred.min():.2%}, max={mem_pred.max():.2%}")

    if cpu_pred.mean() < 0.70:
        logger.error(f"❌ WARNING: Average CPU prediction is {cpu_pred.mean():.2%} - Expected > 70%!")
        logger.error("❌ Model may not be aggressive enough!")
    else:
        logger.info(f"✅ Model is aggressive: avg CPU prediction = {cpu_pred.mean():.2%}")

    # Save model (use MODEL_PATH env var if set, otherwise default to model.pkl)
    model_path = os.getenv("MODEL_PATH", "model.pkl")
    logger.info(f"Saving model to {model_path}...")
    model.save_model(model_path)

    logger.warning("=" * 80)
    logger.warning("✅ AGGRESSIVE model created and saved!")
    logger.warning(f"✅ Model saved to: {model_path}")
    logger.warning(f"✅ Expected predictions: CPU={cpu_pred.mean():.2%}, Memory={mem_pred.mean():.2%}")
    logger.warning("⚠️  This model will trigger aggressive scaling (scale-up/maintain only)")
    logger.warning("⚠️  For production: kubectl exec ... -- python train.py")
    logger.warning("=" * 80)

    return 0


if __name__ == '__main__':
    exit(main())