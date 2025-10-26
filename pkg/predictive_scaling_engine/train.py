#!/usr/bin/env python3
"""
Training script for Predictive Scaling Engine
"""

import sys
import logging
from data_collector import PrometheusDataCollector
from models import HybridPredictiveModel

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def main():
    logger.info("=== Starting Predictive Scaling Model Training ===")
    
    try:
        # Step 1: Collect data
        logger.info("Step 1: Collecting training data from Prometheus...")
        collector = PrometheusDataCollector()
        df = collector.collect_training_data(lookback_days=7)
        
        if df.empty:
            logger.error("No training data collected. Exiting.")
            sys.exit(1)
        
        logger.info(f"Collected {len(df)} data points")
        
        # Step 2: Initialize model
        logger.info("Step 2: Initializing hybrid model...")
        model = HybridPredictiveModel()
        
        # Step 3: Feature engineering
        logger.info("Step 3: Engineering features...")
        df = model.engineer_features(df)
        
        # Step 4: Prepare train/test split
        logger.info("Step 4: Preparing train/test split...")
        X_train, X_test, y_cpu_train, y_cpu_test, y_mem_train, y_mem_test = \
            model.prepare_train_test(df, test_size=0.2)
        
        logger.info(f"Training set size: {len(X_train)}")
        logger.info(f"Test set size: {len(X_test)}")
        
        # Step 5: Train Random Forest
        logger.info("Step 5: Training Random Forest...")
        model.train_random_forest(X_train, y_cpu_train, y_mem_train)
        
        # Step 6: Train XGBoost
        logger.info("Step 6: Training XGBoost...")
        model.train_xgboost(X_train, y_cpu_train, y_mem_train)
        
        # Step 7: Evaluate
        logger.info("Step 7: Evaluating model performance...")
        metrics = model.evaluate(X_test, y_cpu_test, y_mem_test)
        
        logger.info("=== Evaluation Results ===")
        logger.info(f"CPU R² Score: {metrics['cpu_r2']:.4f}")
        logger.info(f"CPU MAE: {metrics['cpu_mae']:.4f}")
        logger.info(f"CPU RMSE: {metrics['cpu_rmse']:.4f}")
        logger.info(f"Memory R² Score: {metrics['mem_r2']:.4f}")
        logger.info(f"Memory MAE: {metrics['mem_mae']:.4f}")
        logger.info(f"Memory RMSE: {metrics['mem_rmse']:.4f}")
        logger.info(f"Overall R² Score: {metrics['overall_r2']:.4f}")
        
        # Step 8: Save model
        logger.info("Step 8: Saving trained model...")
        model.save_model('model.pkl')
        
        logger.info("=== Training Complete ===")
        logger.info(f"Model version: {model.model_version}")
        logger.info(f"Model accuracy (R²): {metrics['overall_r2']:.4f}")
        
        return 0
        
    except Exception as e:
        logger.error(f"Training failed: {e}", exc_info=True)
        return 1


if __name__ == '__main__':
    sys.exit(main())