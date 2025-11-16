#!/usr/bin/env python3
"""
Train predictive model with real Prometheus data
Requires Prometheus to be accessible and have historical data
Falls back to mock data if Prometheus is unavailable
"""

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
        logger.warning("⚠️  No data collected from Prometheus!")
        logger.warning("This could mean:")
        logger.warning("  1. Prometheus was recently deployed (not enough historical data)")
        logger.warning("  2. Prometheus is not accessible from this location")
        logger.warning("  3. The cluster doesn't have node_exporter metrics yet")
        logger.warning("")
        logger.warning("🔄 Falling back to mock data training...")
        
        # Import and run mock training instead
        try:
            from train_mock import generate_mock_data
            df = generate_mock_data(days=7)
            logger.info("✅ Generated mock training data")
        except Exception as e:
            logger.error(f"❌ Failed to generate mock data: {e}")
            return 1
    else:
        logger.info(f"✅ Collected {len(df)} data points from Prometheus")
    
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