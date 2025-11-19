import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_absolute_error, r2_score, mean_squared_error
import xgboost as xgb
import pickle
import logging
from datetime import datetime
from typing import Tuple, Dict

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class HybridPredictiveModel:
    """
    XGBoost-based model for workload prediction with minute-level granularity
    """

    def __init__(self):
        self.xgb_cpu_model = None
        self.xgb_mem_model = None

        self.feature_names = []
        self.model_version = datetime.utcnow().strftime('%Y%m%d_%H%M%S')
        self.accuracy_metrics = {}
    
    def engineer_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Create features from raw metrics with minute-level granularity"""
        logger.info("Engineering features...")

        # Time-based features
        df['hour'] = pd.to_datetime(df['timestamp']).dt.hour
        df['day_of_week'] = pd.to_datetime(df['timestamp']).dt.dayofweek
        df['is_weekend'] = df['day_of_week'].isin([5, 6]).astype(int)
        df['is_business_hours'] = df['hour'].between(9, 17).astype(int)

        # Lag features - minute-level (1, 2, 5, 10 minutes)
        for lag in [1, 2, 5, 10]:
            if 'cpu_usage' in df.columns:
                df[f'cpu_lag_{lag}'] = df['cpu_usage'].shift(lag)
            if 'memory_usage' in df.columns:
                df[f'mem_lag_{lag}'] = df['memory_usage'].shift(lag)

        # Rolling statistics (10-minute window)
        if 'cpu_usage' in df.columns:
            df['cpu_ma_10'] = df['cpu_usage'].rolling(window=10, min_periods=5).mean()
            df['cpu_std_10'] = df['cpu_usage'].rolling(window=10, min_periods=5).std().fillna(0.01)

        if 'memory_usage' in df.columns:
            df['mem_ma_10'] = df['memory_usage'].rolling(window=10, min_periods=5).mean()
            df['mem_std_10'] = df['memory_usage'].rolling(window=10, min_periods=5).std().fillna(0.01)

        # Explicit trend features
        if 'cpu_usage' in df.columns:
            df['cpu_trend'] = df['cpu_usage'].diff().rolling(window=5).mean().fillna(0)

        if 'memory_usage' in df.columns:
            df['mem_trend'] = df['memory_usage'].diff().rolling(window=5).mean().fillna(0)

        # Environmental features (should already be in df if provided)
        # carbon_intensity and hvac_temp are merged during training/inference

        # Target variables
        if 'cpu_usage' in df.columns:
            df['cpu_next'] = df['cpu_usage'].shift(-1)
        if 'memory_usage' in df.columns:
            df['mem_next'] = df['memory_usage'].shift(-1)

        df = df.dropna()
        logger.info(f"Engineered features: {df.shape}")
        return df
    
    def prepare_train_test(self, df: pd.DataFrame, test_size: float = 0.2) -> Tuple:
        """Prepare training and test datasets"""
        self.feature_names = [
            # Temporal features
            'hour', 'day_of_week', 'is_weekend', 'is_business_hours',

            # CPU lags & stats (minute-level: 1, 2, 5, 10)
            'cpu_lag_1', 'cpu_lag_2', 'cpu_lag_5', 'cpu_lag_10',
            'cpu_ma_10', 'cpu_std_10', 'cpu_trend',

            # Memory lags & stats (minute-level: 1, 2, 5, 10)
            'mem_lag_1', 'mem_lag_2', 'mem_lag_5', 'mem_lag_10',
            'mem_ma_10', 'mem_std_10', 'mem_trend',

            # Environmental features
            'carbon_intensity', 'hvac_temp'
        ]
        
        available_features = [f for f in self.feature_names if f in df.columns]
        
        X = df[available_features]
        y_cpu = df['cpu_next'] if 'cpu_next' in df.columns else None
        y_mem = df['mem_next'] if 'mem_next' in df.columns else None
        
        X_train, X_test, y_cpu_train, y_cpu_test = train_test_split(
            X, y_cpu, test_size=test_size, random_state=42, shuffle=False
        )
        _, _, y_mem_train, y_mem_test = train_test_split(
            X, y_mem, test_size=test_size, random_state=42, shuffle=False
        )
        
        return X_train, X_test, y_cpu_train, y_cpu_test, y_mem_train, y_mem_test

    def train_xgboost(self, X_train, y_cpu_train, y_mem_train):
        """Train XGBoost models with optimized hyperparameters"""
        logger.info("Training XGBoost models...")
        
        self.xgb_cpu_model = xgb.XGBRegressor(
            n_estimators=100,
            max_depth=6,
            learning_rate=0.05,
            objective='reg:squarederror',
            random_state=42,
            n_jobs=-1
        )

        self.xgb_mem_model = xgb.XGBRegressor(
            n_estimators=100,
            max_depth=6,
            learning_rate=0.05,
            objective='reg:squarederror',
            random_state=42,
            n_jobs=-1
        )
        
        self.xgb_cpu_model.fit(X_train, y_cpu_train)
        self.xgb_mem_model.fit(X_train, y_mem_train)
        
        logger.info("XGBoost training complete")
    
    def evaluate(self, X_test, y_cpu_test, y_mem_test) -> Dict:
        """Evaluate XGBoost model performance"""
        logger.info("Evaluating models...")

        cpu_pred = self.xgb_cpu_model.predict(X_test)
        mem_pred = self.xgb_mem_model.predict(X_test)
        
        metrics = {
            'cpu_r2': r2_score(y_cpu_test, cpu_pred),
            'cpu_mae': mean_absolute_error(y_cpu_test, cpu_pred),
            'cpu_rmse': np.sqrt(mean_squared_error(y_cpu_test, cpu_pred)),
            'mem_r2': r2_score(y_mem_test, mem_pred),
            'mem_mae': mean_absolute_error(y_mem_test, mem_pred),
            'mem_rmse': np.sqrt(mean_squared_error(y_mem_test, mem_pred)),
            'overall_r2': (r2_score(y_cpu_test, cpu_pred) + r2_score(y_mem_test, mem_pred)) / 2
        }
        
        self.accuracy_metrics = metrics
        
        logger.info(f"CPU R² Score: {metrics['cpu_r2']:.3f}")
        logger.info(f"CPU MAE: {metrics['cpu_mae']:.4f}")
        logger.info(f"CPU RMSE: {metrics['cpu_rmse']:.4f}")
        logger.info(f"Memory R² Score: {metrics['mem_r2']:.3f}")
        logger.info(f"Memory MAE: {metrics['mem_mae']:.4f}")
        logger.info(f"Memory RMSE: {metrics['mem_rmse']:.4f}")
        logger.info(f"Overall R² Score: {metrics['overall_r2']:.3f}")
        
        return metrics
    
    def predict(self, features: pd.DataFrame) -> Tuple[float, float]:
        """Make prediction using XGBoost"""
        cpu_pred = self.xgb_cpu_model.predict(features)[0]
        mem_pred = self.xgb_mem_model.predict(features)[0]

        return float(cpu_pred), float(mem_pred)
    
    def save_model(self, path='model.pkl'):
        """Save trained XGBoost model to pickle file"""
        logger.info(f"Saving model to {path}...")

        model_data = {
            'xgb_cpu': self.xgb_cpu_model,
            'xgb_mem': self.xgb_mem_model,
            'metadata': {
                'version': self.model_version,
                'r2_score': self.accuracy_metrics.get('overall_r2', 0.0),
                'cpu_r2': self.accuracy_metrics.get('cpu_r2', 0.0),
                'mem_r2': self.accuracy_metrics.get('mem_r2', 0.0),
                'created_at': datetime.utcnow().isoformat(),
                'features': self.feature_names,
                'model_type': 'XGBoost'
            }
        }

        with open(path, 'wb') as f:
            pickle.dump(model_data, f)

        logger.info("Model saved successfully")
    
    def load_model(self, path='model.pkl'):
        """Load trained XGBoost model from pickle file"""
        logger.info(f"Loading model from {path}...")

        with open(path, 'rb') as f:
            model_data = pickle.load(f)

        # Load model components (support both old ensemble and new XGBoost-only models)
        self.xgb_cpu_model = model_data.get('xgb_cpu')
        self.xgb_mem_model = model_data.get('xgb_mem')

        # Load metadata
        self.metadata = model_data.get('metadata', {})
        self.model_version = self.metadata.get('version', 'unknown')
        self.accuracy_metrics = {
            'overall_r2': self.metadata.get('r2_score', 0.0),
            'cpu_r2': self.metadata.get('cpu_r2', 0.0),
            'mem_r2': self.metadata.get('mem_r2', 0.0)
        }
        self.feature_names = self.metadata.get('features', [])

        model_type = self.metadata.get('model_type', 'Ensemble')
        logger.info(f"Model loaded (version: {self.model_version}, type: {model_type})")

        return self