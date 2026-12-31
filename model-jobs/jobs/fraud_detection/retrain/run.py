"""
Retrain orchestration for BekeKudiPay fraud detection.

This is the retrain pipeline. The Prefect cron fires every Monday at 06:00
(Africa/Lagos), but a retrain only runs once two complete new weeks of data
have landed, so in practice a real retrain happens every other Monday. When
it runs, this module:

1. Checks the S3 dataset store for new data since the champion was trained
2. If not enough new data: exits cleanly (this is expected and normal)
3. If enough new data: loads the full dataset, trains models, registers the
   best as candidate in MLflow, and notifies the model owner

Key principle: The retrain NEVER auto-promotes to champion. The model owner
reviews the candidate and manually promotes it if satisfied.
"""

from __future__ import annotations

import configparser
import json
import os
import sys
from datetime import datetime, date
from typing import Any, Optional

import pandas as pd
from mlflow import MlflowClient

from retrain.config import retraining_config, load_model_config
from retrain.gates import check_new_data, check_performance

# Training lives in the job root (parent of retrain/)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from training import train
from dataset_store import FraudDatasetStore


def _champion_last_date(
    client: MlflowClient,
    model_name: str,
    alias: str,
) -> Optional[pd.Timestamp]:
    """Read the champion model's data.last_date tag.

    This tells us the cutoff date of the data the current champion
    was trained on. We compare this against the dataset store to
    decide if retraining is needed.
    """
    try:
        mv = client.get_model_version_by_alias(model_name, alias)
    except Exception:
        # No champion yet (first run)
        return None
    tag = (mv.tags or {}).get("data_last_date")
    return pd.Timestamp(tag) if tag else None


def _get_champion_metrics(
    client: MlflowClient,
    model_name: str,
    alias: str,
) -> Optional[dict]:
    """Get the current champion's metrics for comparison."""
    try:
        mv = client.get_model_version_by_alias(model_name, alias)
        run = client.get_run(mv.run_id)
        metrics = run.data.metrics
        # Metrics are logged per algorithm (xgboost_* and lr_*). Read the
        # metrics for whichever model actually won and became champion, so the
        # degradation gate compares the candidate against the right baseline.
        winner = (mv.tags or {}).get("winner", "xgboost")
        prefix = "lr" if winner == "logistic_regression" else "xgboost"
        return {
            "average_precision": metrics.get(f"{prefix}_average_precision", 0),
            "roc_auc": metrics.get(f"{prefix}_roc_auc", 0),
        }
    except Exception:
        return None


def _load_notification_targets() -> tuple:
    """Read notification routing from notification_config.ini.

    Returns the configured email recipients and whether a webhook is enabled.
    In production these would drive a real email/Slack/Teams send; here we
    only display them alongside the printed notification.
    """
    ini_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "notification_config.ini"
    )
    parser = configparser.ConfigParser()
    if not parser.read(ini_path):
        return "", False
    recipients = parser.get("email", "recipients", fallback="")
    webhook_enabled = parser.getboolean(
        "notification", "webhook_enabled", fallback=False
    )
    return recipients, webhook_enabled


def _send_notification(result: dict, cfg) -> None:
    """Notify the model owner about the retrain outcome.

    In this reference implementation, we just print the notification.
    In production, this would send an email, Slack message, or Teams
    webhook with the retrain results and a link to the MLflow candidate.

    Routing (recipients, webhook) lives in notification_config.ini, and the
    notify_on switches in model-config.yml decide which outcomes notify.
    """
    status = result.get("status", "unknown")

    # Honor the notify_on_* switches from model-config.yml.
    should_notify = {
        "completed": cfg.notify_on_success,
        "skipped": cfg.notify_on_skip,
        "failed": cfg.notify_on_failure,
    }.get(status, True)
    if not should_notify:
        return

    recipients, webhook_enabled = _load_notification_targets()

    print()
    print("=" * 60)
    print(f"RETRAIN NOTIFICATION - {cfg.model_name}")
    print("=" * 60)
    print(f"  Status: {status}")
    print(f"  Time: {datetime.now().isoformat()}")
    if recipients:
        print(f"  Recipients: {recipients}")
    if webhook_enabled:
        print("  Webhook: enabled")

    if status == "completed":
        print(f"  Winner: {result.get('winner', 'N/A')}")
        print(f"  Model version: {result.get('model_version', 'N/A')}")
        print(f"  Avg Precision: {result.get('avg_precision', 'N/A')}")
        print(f"  ROC AUC: {result.get('roc_auc', 'N/A')}")
        tracking_uri = os.environ.get("MLFLOW_TRACKING_URI", "http://mlflow:5000")
        print(f"  MLflow: {tracking_uri}/#/models/{cfg.model_name}")
        print()
        print(f"  >>> Go to MLflow, review the candidate, and promote to champion <<<")
    elif status == "skipped":
        print(f"  Reason: {result.get('reason', 'N/A')}")
    elif status == "failed":
        print(f"  Error: {result.get('error', 'N/A')}")

    print("=" * 60)
    print()


def run_retrain() -> dict:
    """Main retrain orchestration function.

    Called by main.py when JOB_MODE=retrain.

    Returns:
        Dict with retrain results (status, metrics, version, etc.)
    """
    cfg = retraining_config()
    tracking_uri = os.environ.get("MLFLOW_TRACKING_URI", "http://mlflow:5000")
    print(f"[RETRAIN] Starting weekly retrain for {cfg.model_name}")
    print(f"[RETRAIN] Tracking URI: {tracking_uri}")
    print(f"[RETRAIN] Dataset: s3://{cfg.dataset_bucket}/{cfg.dataset_prefix}")
    print()

    # 1. Load the dataset store
    store = FraudDatasetStore()
    client = MlflowClient(tracking_uri=tracking_uri)

    # 2. Check the dataset store for the latest data
    print("[RETRAIN] Checking dataset store...")
    try:
        dataset_last = store.get_latest_timestamp()
        summary = store.get_data_summary()
        print(f"  Total rows in store: {summary['rows']:,}")
        print(f"  Fraud rate: {summary['fraud_rate']}%")
        print(f"  Date range: {summary['date_range']}")
    except Exception as e:
        error_msg = f"Failed to read dataset store: {e}"
        print(f"[RETRAIN] ERROR: {error_msg}")
        return {"status": "failed", "error": error_msg}

    print()

    # 3. Check the champion's training data date
    champion_last = _champion_last_date(
        client, cfg.model_name, cfg.champion_alias,
    )
    if champion_last:
        print(f"[RETRAIN] Champion trained on data through: {champion_last.date()}")
    else:
        print(f"[RETRAIN] No champion found. This will be the first model.")
    print()

    # 4. New data gate: is there enough new data to justify retraining?
    verdict = check_new_data(
        dataset_last,
        champion_last,
        min_new_weeks=cfg.min_new_weeks,
        require_complete_weeks=cfg.require_complete_weeks,
    )
    print(f"[RETRAIN] New data check: {verdict.reason}")

    if not verdict.has_new_data:
        print(f"[RETRAIN] No retrain needed. Exiting.")
        result = {
            "status": "skipped",
            "reason": verdict.reason,
            "dataset_last_date": str(dataset_last.date()) if dataset_last else None,
            "champion_last_date": str(champion_last.date()) if champion_last else None,
        }
        _send_notification(result, cfg)
        return result

    print(f"[RETRAIN] New data found. Proceeding with retrain.")
    print()

    # 5. Get champion metrics for comparison
    champion_metrics = _get_champion_metrics(client, cfg.model_name, cfg.champion_alias)

    # 6. Run training
    print("[RETRAIN] Starting training...")
    try:
        data_last_date_str = str(dataset_last.date()) if dataset_last else None
        train_result = train(
            data_last_date=data_last_date_str,
            experiment_name=cfg.model_name,
        )

        # Add champion metrics for comparison in the gates
        train_result["champion_metrics"] = champion_metrics

    except Exception as e:
        error_msg = f"Training failed: {e}"
        print(f"[RETRAIN] ERROR: {error_msg}")
        import traceback
        traceback.print_exc()
        result = {"status": "failed", "error": error_msg}
        _send_notification(result, cfg)
        return result

    print()

    # 7. Run performance gates
    print("[RETRAIN] Checking performance gates...")
    perf_verdict = check_performance(train_result, cfg)
    print(f"  {perf_verdict.reason}")

    # 8. Build the result
    metrics = train_result.get("metrics", {})
    model_version = train_result.get("model_version", "N/A")
    winner = train_result.get("winner", "N/A")

    result = {
        "status": "completed",
        "winner": winner,
        "model_version": model_version,
        "avg_precision": metrics.get("average_precision", 0),
        "roc_auc": metrics.get("roc_auc", 0),
        "performance_gate_passed": perf_verdict.passed,
        "performance_gate_reason": perf_verdict.reason,
        "data_last_date": str(dataset_last.date()) if dataset_last else None,
        "new_weeks": verdict.new_weeks,
        "note": "Candidate registered. Model owner must review and promote to champion.",
    }

    print()
    print(f"[RETRAIN] RETRAIN COMPLETE - {cfg.model_name}")
    print(f"  Winner: {winner}")
    print(f"  Version: {model_version}")
    print(f"  Avg Precision: {metrics.get('average_precision', 'N/A')}")
    print(f"  ROC AUC: {metrics.get('roc_auc', 'N/A')}")
    print(f"  Performance gate: {'PASSED' if perf_verdict.passed else 'NOT PASSED'}")
    print(f"  MLflow: {tracking_uri}/#/models/{cfg.model_name}")
    print()
    print(f"  >>> Go to MLflow, review the candidate, and promote to champion <<<")
    print()

    _send_notification(result, cfg)

    return result


if __name__ == "__main__":
    result = run_retrain()
    print(json.dumps(result, indent=2, default=str))
