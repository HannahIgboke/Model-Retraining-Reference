"""
Training module for the BekeKudiPay fraud detection model.

This module handles:
1. Loading data from the dataset store (S3)
2. Feature engineering
3. Training XGBoost and Logistic Regression models
4. Logging results to MLflow
5. Selecting the best model and registering it
"""

import os
import json
import yaml
from datetime import datetime
from typing import Optional, Tuple, Dict

import pandas as pd
import numpy as np
import mlflow
import mlflow.sklearn
from mlflow import MlflowClient

from sklearn.model_selection import train_test_split
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    roc_auc_score,
    precision_recall_curve,
    classification_report,
)

import xgboost as xgb

from features import engineer_features, get_feature_columns, get_categorical_columns
from dataset_store import FraudDatasetStore, load_model_config


MODEL_CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "model-config.yml")


def load_config() -> dict:
    """Load model configuration."""
    with open(MODEL_CONFIG_PATH, "r") as f:
        return yaml.safe_load(f)


def prepare_features(df: pd.DataFrame, config: dict) -> Tuple[pd.DataFrame, pd.Series]:
    """Prepare features and labels from raw transaction data.

    This includes feature engineering, encoding, and scaling.
    """
    # Engineer features
    df_features = engineer_features(df)

    # Separate features and labels
    label_col = config["data"]["label_column"]
    y = df_features[label_col].astype(int)
    X = df_features.drop(columns=[label_col, "transaction_id", "timestamp", "week_of_year"],
                          errors="ignore")

    return X, y


def build_preprocessor(config: dict) -> ColumnTransformer:
    """Build a column transformer for preprocessing categorical and numeric features."""
    numeric_features = get_feature_columns()
    categorical_features = get_categorical_columns()

    # Only include categorical columns that actually exist in our data
    # (they exist after feature engineering)

    numeric_transformer = Pipeline(steps=[
        ("scaler", StandardScaler()),
    ])

    categorical_transformer = Pipeline(steps=[
        ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
    ])

    preprocessor = ColumnTransformer(
        transformers=[
            ("num", numeric_transformer, numeric_features),
            ("cat", categorical_transformer, categorical_features),
        ],
        remainder="drop",
    )

    return preprocessor


def train_xgboost(X_train, y_train, X_val, y_val, params: dict) -> xgb.XGBClassifier:
    """Train an XGBoost classifier with early stopping."""
    model_params = params.copy()
    # Keep early_stopping_rounds in model params for newer XGBoost versions
    # where it's passed to the constructor, not fit()
    early_stopping = model_params.get("early_stopping_rounds", 20)

    model = xgb.XGBClassifier(
        **model_params,
        use_label_encoder=False,
        verbosity=0,
    )

    model.fit(
        X_train, y_train,
        eval_set=[(X_val, y_val)],
        verbose=False,
    )

    return model


def train_logistic_regression(X_train, y_train, params: dict) -> LogisticRegression:
    """Train a Logistic Regression baseline model."""
    model = LogisticRegression(**params)
    model.fit(X_train, y_train)
    return model


def evaluate_model(model, X_val, y_val) -> Dict:
    """Evaluate a model and return metrics."""
    y_pred_proba = model.predict_proba(X_val)[:, 1]
    y_pred = model.predict(X_val)

    avg_precision = average_precision_score(y_val, y_pred_proba)
    roc_auc = roc_auc_score(y_val, y_pred_proba)

    # Calculate precision at different recall thresholds
    precisions, recalls, thresholds = precision_recall_curve(y_val, y_pred_proba)

    metrics = {
        "average_precision": round(avg_precision, 4),
        "roc_auc": round(roc_auc, 4),
        "n_train": len(y_val),  # actually validation set size
        "n_fraud_val": int(y_val.sum()),
    }

    # Add classification report as a string representation
    report = classification_report(y_val, y_pred, output_dict=True)
    metrics["classification_report"] = json.dumps(report)

    return metrics


def train(
    data_last_date: Optional[str] = None,
    experiment_name: str = "fraud_detection",
) -> Dict:
    """Main training function. Trains models and logs to MLflow.

    Args:
        data_last_date: ISO date string of the latest data point used in training.
                        Only provided during retraining. For initial training, it is
                        derived from the data.
        experiment_name: MLflow experiment name.

    Returns:
        Dict with training results including model version, winner, and metrics.
    """
    config = load_model_config()
    model_cfg = config["model"]

    # 1. Load data from S3
    print("=" * 60)
    print("TRAINING PIPELINE - BekeKudiPay Fraud Detection")
    print("=" * 60)
    print()
    print("Loading dataset from S3...")
    store = FraudDatasetStore(config)
    df = store.load_all()

    if df.empty:
        raise RuntimeError("No data found in the dataset store. "
                           "Run the data ingestion pipeline first.")

    print(f"\nDataset loaded: {len(df):,} transactions")
    n_fraud = df["is_fraud"].sum()
    print(f"Fraud cases: {n_fraud:,} ({n_fraud/len(df)*100:.2f}%)")
    print()

    # Determine data_last_date if not provided
    if data_last_date is None:
        data_last_date = str(pd.to_datetime(df["timestamp"]).max().date())

    # 2. Prepare features
    print("Engineering features...")
    X, y = prepare_features(df, config)
    print(f"Feature matrix: {X.shape[0]:,} rows, {X.shape[1]} columns")
    print()

    # 3. Split data
    val_size = model_cfg["evaluation"]["validation_split"]
    X_train, X_val, y_train, y_val = train_test_split(
        X, y, test_size=val_size, random_state=42, stratify=y,
    )
    print(f"Train/validation split: {len(X_train):,} / {len(X_val):,}")
    print(f"  Train fraud rate: {y_train.mean()*100:.2f}%")
    print(f"  Validation fraud rate: {y_val.mean()*100:.2f}%")
    print()

    # 4. Build preprocessor
    preprocessor = build_preprocessor(config)

    # 5. MLflow setup
    tracking_uri = os.environ.get("MLFLOW_TRACKING_URI", "http://mlflow:5000")
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment(experiment_name)
    client = MlflowClient(tracking_uri=tracking_uri)

    team = config.get("team", "unknown")

    # Set team tag on the experiment
    mlflow.set_experiment_tag("team", team)

    results = {}

    with mlflow.start_run(run_name=f"train_{datetime.now().strftime('%Y%m%d_%H%M%S')}") as run:
        run_id = run.info.run_id
        print(f"MLflow Run ID: {run_id}")
        print()

        # Log config
        mlflow.log_params({
            "model_type": model_cfg["primary"]["algorithm"],
            "data_rows": len(df),
            "fraud_rate": round(y.mean() * 100, 2),
            "data_last_date": data_last_date,
            "team": team,
        })

        # 6. Train models
        models = {}

        # 6a. Preprocess data for sklearn models
        preprocessor.fit(X_train)
        X_train_encoded = preprocessor.transform(X_train)
        X_val_encoded = preprocessor.transform(X_val)

        # 6b. XGBoost
        print("Training XGBoost model...")
        xgb_model = train_xgboost(
            X_train_encoded, y_train,
            X_val_encoded, y_val,
            model_cfg["primary"]["params"],
        )
        xgb_metrics = evaluate_model(xgb_model, X_val_encoded, y_val)
        models["xgboost"] = (xgb_model, xgb_metrics, preprocessor)
        print(f"  Average Precision: {xgb_metrics['average_precision']:.4f}")
        print(f"  ROC AUC: {xgb_metrics['roc_auc']:.4f}")
        print()

        # Log XGBoost metrics
        for metric_name, metric_value in xgb_metrics.items():
            if isinstance(metric_value, (int, float)):
                mlflow.log_metric(f"xgboost_{metric_name}", metric_value)

        mlflow.log_params({
            f"xgboost_{k}": v for k, v in model_cfg["primary"]["params"].items()
            if isinstance(v, (str, int, float))
        })

        # 6c. Logistic Regression (baseline)
        print("Training Logistic Regression baseline...")
        lr_model = train_logistic_regression(
            X_train_encoded, y_train,
            model_cfg["baseline"]["params"],
        )
        lr_metrics = evaluate_model(lr_model, X_val_encoded, y_val)
        models["logistic_regression"] = (lr_model, lr_metrics, preprocessor)
        print(f"  Average Precision: {lr_metrics['average_precision']:.4f}")
        print(f"  ROC AUC: {lr_metrics['roc_auc']:.4f}")
        print()

        # Log LR metrics
        for metric_name, metric_value in lr_metrics.items():
            if isinstance(metric_value, (int, float)):
                mlflow.log_metric(f"lr_{metric_name}", metric_value)

        # 7. Select the best model
        primary_metric = model_cfg["evaluation"]["primary_metric"]
        print(f"Comparing models on '{primary_metric}'...")

        best_model_name = None
        best_score = -1
        for name, (_, metrics, _) in models.items():
            score = metrics.get(primary_metric, 0)
            print(f"  {name}: {primary_metric} = {score:.4f}")
            if score > best_score:
                best_score = score
                best_model_name = name

        print(f"\nWinner: {best_model_name} ({primary_metric} = {best_score:.4f})")
        print()

        # 8. Register the best model
        best_model, best_metrics, best_preprocessor = models[best_model_name]

        # Wrap the model with its preprocessor in a pipeline
        model_pipeline = Pipeline(steps=[
            ("preprocessor", best_preprocessor),
            ("classifier", best_model),
        ])

        # Log the model
        model_name = config.get("model_name", "fraud_detection")

        mlflow.sklearn.log_model(
            sk_model=model_pipeline,
            artifact_path="model",
            registered_model_name=model_name,
            input_example=X_val.iloc[:5],
        )

        # Log feature importance (if available)
        if hasattr(best_model, "feature_importances_"):
            importances = best_model.feature_importances_
            feature_names = (
                best_preprocessor.get_feature_names_out()
            )
            importance_dict = dict(zip(feature_names, importances))
            mlflow.log_dict(importance_dict, "feature_importances.json")

        # Get the registered model version
        latest_versions = client.get_latest_versions(model_name, stages=["None"])
        model_version_str = latest_versions[0].version if latest_versions else "1"
        model_version = int(model_version_str)
        client.set_registered_model_tag(model_name, "team", team)
        client.set_registered_model_tag(model_name, "winner", best_model_name)
        client.set_registered_model_tag(model_name, "data_last_date", data_last_date)

        # Set the candidate alias
        candidate_alias = config.get("serving", {}).get("candidate_alias", "candidate")
        client.set_registered_model_alias(model_name, candidate_alias, model_version_str)

        # Set tags on the model version
        client.set_model_version_tag(model_name, model_version_str, "winner", best_model_name)
        client.set_model_version_tag(model_name, model_version_str, "model_type", best_model_name)
        client.set_model_version_tag(model_name, model_version_str, "data_last_date", data_last_date)

        print(f"Registered model: {model_name} (version {model_version})")
        print(f"  Alias: {candidate_alias}")
        print(f"  Winner: {best_model_name}")
        print(f"  Data last date: {data_last_date}")
        print()

        # 9. Compile results
        results = {
            "run_id": run_id,
            "model_version": model_version,
            "winner": best_model_name,
            "primary_metric": primary_metric,
            "primary_score": best_score,
            "data_last_date": data_last_date,
            "metrics": best_metrics,
            "all_metrics": {
                name: metrics
                for name, (_, metrics, _) in models.items()
            },
        }

    print("Training complete!")
    print(f"  Model version: {results['model_version']}")
    print(f"  Winner: {results['winner']}")
    print(f"  MLflow URI: {tracking_uri}/#/models/{model_name}")
    print()

    return results


if __name__ == "__main__":
    results = train()
    print(json.dumps(results, indent=2, default=str))



