"""
Feature engineering for BekeKudiPay fraud detection.

Takes raw transaction data and produces the feature set used for training
and prediction. Keeping feature engineering in one place ensures consistency
between training, retraining, and serving.
"""

import pandas as pd
import numpy as np


def engineer_features(df: pd.DataFrame) -> pd.DataFrame:
    """Transform raw transaction data into model features.

    Args:
        df: Raw transaction DataFrame with columns from the dataset store.

    Returns:
        DataFrame with engineered features ready for model input.
    """
    features = df.copy()

    # 1. Log transform amount (handles skew)
    features["log_amount"] = np.log1p(features["amount"])

    # 2. Amount bins (captures non-linear effects)
    features["amount_bin"] = pd.cut(
        features["amount"],
        bins=[0, 5000, 20000, 50000, 100000, 500000, 1e10],
        labels=["micro", "small", "medium", "large", "very_large", "jumbo"],
    )

    # 3. Time-based features
    features["is_night"] = ((features["transaction_hour"] >= 22) |
                             (features["transaction_hour"] <= 5)).astype(int)
    features["is_business_hours"] = (
        (features["transaction_hour"] >= 9) &
        (features["transaction_hour"] <= 17)
    ).astype(int)

    # 4. Customer profile features
    features["tenure_years"] = features["customer_tenure_days"] / 365.0
    features["is_new_customer"] = (features["customer_tenure_days"] < 30).astype(int)
    features["is_established"] = (features["customer_tenure_days"] > 365).astype(int)
    features["age_group"] = pd.cut(
        features["customer_age"],
        bins=[0, 25, 35, 50, 100],
        labels=["young", "mid_young", "mid", "senior"],
    )

    # 5. Risk indicators
    features["has_fraud_history"] = (features["previous_fraud_alerts"] > 0).astype(int)
    features["high_risk_distance"] = (features["distance_from_home"] > 50).astype(int)

    # 6. City-level features (simplified - in production this would use target encoding)
    # We create a simple high/medium/low risk city mapping
    high_risk_cities = ["Lagos", "Abidjan"]
    medium_risk_cities = ["Accra", "Dakar", "Port Harcourt"]
    features["city_risk"] = features["city"].apply(
        lambda c: 2 if c in high_risk_cities else (1 if c in medium_risk_cities else 0)
    )

    return features


def get_feature_columns() -> list:
    """Return the list of feature columns expected by the trained model.

    This must match the output of engineer_features().
    """
    return [
        "log_amount",
        "is_night",
        "is_business_hours",
        "tenure_years",
        "is_new_customer",
        "is_established",
        "has_fraud_history",
        "high_risk_distance",
        "city_risk",
        "customer_age",
        "customer_tenure_days",
        "transaction_hour",
        "is_weekend",
        "distance_from_home",
        "previous_fraud_alerts",
        "account_verified",
    ]


def get_categorical_columns() -> list:
    """Return the list of categorical feature columns that need encoding."""
    return [
        "merchant_category",
        "amount_bin",
        "age_group",
    ]
