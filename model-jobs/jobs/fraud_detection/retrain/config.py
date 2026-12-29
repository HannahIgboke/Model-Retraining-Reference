"""
Configuration for the BekeKudiPay fraud detection retraining pipeline.

Reads the retraining block from model-config.yml and provides a typed
configuration object. This is the bridge between the declarative config
and the runtime retraining code.
"""

import os
from dataclasses import dataclass
from typing import Optional
import yaml


HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL_CONFIG_PATH = os.path.join(HERE, "model-config.yml")


class RetrainConfigError(Exception):
    """Raised when model-config.yml is missing something retraining needs."""


@dataclass(frozen=True)
class RetrainConfig:
    # Identity
    model_name: str
    team: str

    # Data layer
    dataset_prefix: str
    dataset_bucket: str
    label_column: str

    # Retraining claim (mirrors model-config.yml)
    enabled: bool
    schedule: Optional[str]
    timezone: Optional[str]
    backfill_start_date: str
    min_new_weeks: int
    require_complete_weeks: bool

    # Performance gates
    min_avg_precision: float
    min_roc_auc: float
    max_degradation_vs_champion_pct: float

    # Serving
    champion_alias: str
    candidate_alias: str

    # Notification
    notify_on_success: bool
    notify_on_skip: bool
    notify_on_failure: bool


def _require(mapping: dict, key: str, section: str):
    if not isinstance(mapping, dict) or key not in mapping:
        raise RetrainConfigError(f"Missing required key '{section}.{key}' in model-config.yml")
    return mapping[key]


def load_model_config(path: Optional[str] = None) -> dict:
    """Load model-config.yml from the job folder."""
    cfg_path = path or MODEL_CONFIG_PATH
    with open(cfg_path, "r") as f:
        return yaml.safe_load(f)


def retraining_config(config: Optional[dict] = None) -> RetrainConfig:
    """Build a RetrainConfig from model-config.yml."""
    cfg = config or load_model_config()

    model_name = _require(cfg, "model_name", "root")
    team = _require(cfg, "team", "root")

    data = cfg.get("data", {})
    dataset_prefix = _require(data, "dataset_prefix", "data")
    dataset_bucket = data.get("dataset_bucket", "fraud-dataset")
    label_column = data.get("label_column", "is_fraud")

    rt = cfg.get("retraining", {})
    serving = cfg.get("serving", {})

    return RetrainConfig(
        model_name=model_name,
        team=team,
        dataset_prefix=dataset_prefix,
        dataset_bucket=dataset_bucket,
        label_column=label_column,
        enabled=bool(rt.get("enabled", False)),
        schedule=(rt.get("schedule") or "").strip() or None,
        timezone=(rt.get("timezone") or "").strip() or None,
        backfill_start_date=str(rt.get("backfill_start_date", "")),
        min_new_weeks=int(rt.get("min_new_weeks", 1)),
        require_complete_weeks=bool(rt.get("require_complete_weeks", True)),
        min_avg_precision=float(rt.get("min_avg_precision", 0.30)),
        min_roc_auc=float(rt.get("min_roc_auc", 0.75)),
        max_degradation_vs_champion_pct=float(rt.get("max_degradation_vs_champion_pct", 5.0)),
        champion_alias=str(serving.get("champion_alias", "champion")),
        candidate_alias=str(serving.get("candidate_alias", "candidate")),
        notify_on_success=bool(rt.get("notify_on", {}).get("success", True)),
        notify_on_skip=bool(rt.get("notify_on", {}).get("skip", True)),
        notify_on_failure=bool(rt.get("notify_on", {}).get("failure", True)),
    )
