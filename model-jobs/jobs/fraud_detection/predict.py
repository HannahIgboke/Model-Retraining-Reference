"""
Prediction module for BekeKudiPay fraud detection.

Loads the champion model from MLflow and runs predictions.
Used by the serving endpoint and for manual testing.
"""

import os
import json
import yaml
from typing import Dict, List, Any

import pandas as pd
import numpy as np
import mlflow
from mlflow import MlflowClient

from features import engineer_features, get_feature_columns, get_categorical_columns


def load_model(
    model_name: str = "fraud_detection",
    alias: str = "champion",
) -> Any:
    """Load a model from the MLflow Model Registry.

    Args:
        model_name: Name of the registered model.
        alias: Model alias to load (e.g., "champion", "candidate").

    Returns:
        The loaded model pipeline (includes preprocessing).
    """
    tracking_uri = os.environ.get("MLFLOW_TRACKING_URI", "http://mlflow:5000")
    mlflow.set_tracking_uri(tracking_uri)

    model_uri = f"models:/{model_name}@{alias}"
    print(f"Loading model from {model_uri}...")

    try:
        model = mlflow.sklearn.load_model(model_uri)
        print(f"Model loaded successfully.")
        return model
    except Exception as e:
        print(f"Could not load model with alias '{alias}': {e}")
        print("Falling back to latest version...")
        try:
            model = mlflow.sklearn.load_model(f"models:/{model_name}/latest")
            return model
        except Exception as e2:
            raise RuntimeError(f"Could not load any version of {model_name}: {e2}")


def predict(
    instances: List[Dict],
    model_name: str = "fraud_detection",
    alias: str = "champion",
) -> List[Dict]:
    """Run predictions on input instances.

    Args:
        instances: List of dictionaries, each representing a transaction.
        model_name: Name of the registered model.
        alias: Model alias to load.

    Returns:
        List of prediction results with fraud probability and binary prediction.
    """
    if not instances:
        return []

    model = load_model(model_name, alias)

    # Convert to DataFrame
    df = pd.DataFrame(instances)

    # Engineer features
    df_features = engineer_features(df)

    # Keep only the columns the model expects. These come from features.py,
    # the single source of truth for the feature set, so training and serving
    # never drift apart.
    expected_cols = get_feature_columns() + get_categorical_columns()
    available_cols = [c for c in expected_cols if c in df_features.columns]
    X = df_features[available_cols]

    # Predict
    probabilities = model.predict_proba(X)[:, 1]
    predictions = (probabilities >= 0.5).astype(int)

    # Format results
    results = []
    for i in range(len(df)):
        results.append({
            "fraud_probability": round(float(probabilities[i]), 4),
            "prediction": int(predictions[i]),
            "is_fraud_risk": "HIGH" if predictions[i] == 1 else "LOW",
        })

    return results


if __name__ == "__main__":
    # Test prediction
    test_instance = {
        "amount": 25000.0,
        "merchant_category": "retail",
        "customer_age": 32,
        "customer_tenure_days": 180,
        "transaction_hour": 14,
        "is_weekend": False,
        "city": "Lagos",
        "distance_from_home": 3.5,
        "previous_fraud_alerts": 0,
        "account_verified": True,
    }

    try:
        results = predict([test_instance])
        print(json.dumps(results, indent=2))
    except RuntimeError as e:
        print(f"Prediction failed: {e}")
        print("This is expected if no model has been registered yet.")
