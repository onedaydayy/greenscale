import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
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
    Hybrid model combining Random Forest and XGBoost for workload prediction
    """
    
    def __init__(self):
        self.rf_cpu_model = None
        self.rf_mem_model = None
        self.xgb_cpu_model = None
        self.xgb_mem_model = None
        
        self.feature_names = []
        self.model_version = datetime.utcnow().strftime('%Y%m%d_%H%M%S')
        self.accuracy_metrics = {}
    
    def engineer_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Create features from raw metrics
        """
        logger.info("Engineering features...")
        
        # Time-based features
        df['hour'] = pd.to_datetime(df['timestamp']).dt.hour
        df['day_of_week'] = pd.to_datetime(df['timestamp']).dt.dayofweek
        df['is_weekend'] = df['day_of_week'].isin([5, 6]).astype(int)
        df['is_business_hours'] = df['hour'].between(9, 17).astype(int)
        
        # Lag features (previous values)
        for lag in [1, 2, 6, 24]:  # 1min, 2min, 6min, 24min ago
            if 'cpu_usage' in df.columns:
                df[f'cpu_lag_{lag}'] = df['cpu_usage'].shift(lag)
            if 'memory_usage' in df.columns:
                df[f'mem_lag_{lag}'] = df['memory_usage'].shift(lag)
        
        # Rolling statistics (moving averages)
        if 'cpu_usage' in df.columns:
            df['cpu_ma_10'] = df['cpu_usage'].rolling(window=10, min_periods=1).mean()
            df['cpu_std_10'] = df['cpu_usage'].rolling(window=10, min_periods=1).std()
        
        if 'memory_usage' in df.columns:
            df['mem_ma_10'] = df['memory_usage'].rolling(window=10, min_periods=1).mean()
            df['mem_std_10'] = df['memory_usage'].rolling(window=10, min_periods=1).std()
        
        # Target variables (predict next values)
        if 'cpu_usage' in df.columns:
            df['cpu_next'] = df['cpu_usage'].shift(-1)
        if 'memory_usage' in df.columns:
            df['mem_next'] = df['memory_usage'].shift(-1)
        
        # Drop NaN rows
        df = df.dropna()
        
        logger.info(f"Engineered features: {df.shape}")
        return df
    
    def prepare_train_test(self, df: pd.DataFrame, test_size: float = 0.2) -> Tuple:
        """
        Prepare training and test datasets
        """
        # Select features
        self.feature_names = [
            'hour', 'day_of_week', 'is_weekend', 'is_business_hours',
            'cpu_lag_1', 'cpu_lag_2', 'cpu_lag_6', 'cpu_lag_24',
            'mem_lag_1', 'mem_lag_2', 'mem_lag_6', 'mem_lag_24',
            'cpu_ma_10', 'cpu_std_10', 'mem_ma_10', 'mem_std_10'
        ]
        
        # Filter available features
        available_features = [f for f in self.feature_names if f in df.columns]
        
        X = df[available_features]
        y_cpu = df['cpu_next'] if 'cpu_next' in df.columns else None
        y_mem = df['mem_next'] if 'mem_next' in df.columns else None
        
        # Split data
        X_train, X_test, y_cpu_train, y_cpu_test = train_test_split(
            X, y_cpu, test_size=test_size, random_state=42, shuffle=False
        )
        _, _, y_mem_train, y_mem_test = train_test_split(
            X, y_mem, test_size=test_size, random_state=42, shuffle=False
        )
        
        return X_train, X_test, y_cpu_train, y_cpu_test, y_mem_train, y_mem_test
    
    def train_random_forest(self, X_train, y_cpu_train, y_mem_train):
        """Train Random Forest models"""
        logger.info("Training Random Forest models...")
        
        self.rf_cpu_model = RandomForestRegressor(
            n_estimators=100,
            max_depth=15,
            min_samples_split=5,
            random_state=42,
            n_jobs=-1
        )
        
        self.rf_mem_model = RandomForestRegressor(
            n_estimators=100,
            max_depth=15,
            min_samples_split=5,
            random_state=42,
            n_jobs=-1
        )
        
        self.rf_cpu_model.fit(X_train, y_cpu_train)
        self.rf_mem_model.fit(X_train, y_mem_train)
        
        logger.info("Random Forest training complete")
    
    def train_xgboost(self, X_train, y_cpu_train, y_mem_train):
        """Train XGBoost models"""
        logger.info("Training XGBoost models...")
        
        self.xgb_cpu_model = xgb.XGBRegressor(
            n_estimators=100,
            max_depth=6,
            learning_rate=0.1,
            random_state=42,
            n_jobs=-1
        )
        
        self.xgb_mem_model = xgb.XGBRegressor(
            n_estimators=100,
            max_depth=6,
            learning_rate=0.1,
            random_state=42,
            n_jobs=-1
        )
        
        self.xgb_cpu_model.fit(X_train, y_cpu_train)
        self.xgb_mem_model.fit(X_train, y_mem_train)
        
        logger.info("XGBoost training complete")
    
    def evaluate(self, X_test, y_cpu_test, y_mem_test) -> Dict:
        """Evaluate model performance"""
        logger.info("Evaluating models...")
        
        # Random Forest predictions
        rf_cpu_pred = self.rf_cpu_model.predict(X_test)
        rf_mem_pred = self.rf_mem_model.predict(X_test)
        
        # XGBoost predictions
        xgb_cpu_pred = self.xgb_cpu_model.predict(X_test)
        xgb_mem_pred = self.xgb_mem_model.predict(X_test)
        
        # Ensemble (average)
        cpu_pred = (rf_cpu_pred + xgb_cpu_pred) / 2
        mem_pred = (rf_mem_pred + xgb_mem_pred) / 2
        
        # Calculate metrics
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
        logger.info(f"Memory R² Score: {metrics['mem_r2']:.3f}")
        logger.info(f"Overall R² Score: {metrics['overall_r2']:.3f}")
        
        return metrics
    
    def predict(self, features: pd.DataFrame) -> Tuple[float, float]:
        """
        Make prediction using ensemble
        """
        # RF predictions
        rf_cpu = self.rf_cpu_model.predict(features)[0]
        rf_mem = self.rf_mem_model.predict(features)[0]
        
        # XGB predictions
        xgb_cpu = self.xgb_cpu_model.predict(features)[0]
        xgb_mem = self.xgb_mem_model.predict(features)[0]
        
        # Ensemble average
        cpu_pred = (rf_cpu + xgb_cpu) / 2
        mem_pred = (rf_mem + xgb_mem) / 2
        
        return float(cpu_pred), float(mem_pred)
    
    def save_model(self, filepath: str = 'model.pkl'):
        """Save trained models"""
        logger.info(f"Saving model to {filepath}...")
        
        model_data = {
            'rf_cpu_model': self.rf_cpu_model,
            'rf_mem_model': self.rf_mem_model,
            'xgb_cpu_model': self.xgb_cpu_model,
            'xgb_mem_model': self.xgb_mem_model,
            'feature_names': self.feature_names,
            'model_version': self.model_version,
            'accuracy_metrics': self.accuracy_metrics,
            'trained_at': datetime.utcnow().isoformat()
        }
        
        with open(filepath, 'wb') as f:
            pickle.dump(model_data, f)
        
        logger.info("Model saved successfully")
    
    def load_model(self, filepath: str = 'model.pkl'):
        """Load trained models"""
        logger.info(f"Loading model from {filepath}...")
        
        with open(filepath, 'rb') as f:
            model_data = pickle.load(f)
        
        self.rf_cpu_model = model_data['rf_cpu_model']
        self.rf_mem_model = model_data['rf_mem_model']
        self.xgb_cpu_model = model_data['xgb_cpu_model']
        self.xgb_mem_model = model_data['xgb_mem_model']
        self.feature_names = model_data['feature_names']
        self.model_version = model_data['model_version']
        self.accuracy_metrics = model_data['accuracy_metrics']
        
        logger.info(f"Model loaded (version: {self.model_version})")
        logger.info(f"Accuracy: {self.accuracy_metrics.get('overall_r2', 0):.3f}")