"""
Decision gates for the BekeKudiPay fraud detection retraining pipeline.

These gates determine whether a retrain should happen and whether the
resulting candidate is good enough to notify the model owner about.

Key principle: The retrain pipeline never auto-promotes to champion.
It registers a candidate and notifies the model owner for manual review.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

import pandas as pd


@dataclass(frozen=True)
class NewDataVerdict:
    """Decision on whether there is enough new data to justify a retrain."""
    has_new_data: bool
    dataset_last_date: Optional[pd.Timestamp]
    champion_last_date: Optional[pd.Timestamp]
    new_weeks: int
    reason: str


@dataclass(frozen=True)
class PerformanceVerdict:
    """Decision on whether the new model clears the performance gates."""
    passed: bool
    reason: str
    candidate_score: Optional[float]
    champion_score: Optional[float]
    threshold: Optional[float]


# ============================================================
# 1. NEW DATA GATE
# ============================================================

def check_new_data(
    dataset_last_date: Optional[pd.Timestamp],
    champion_last_date: Optional[pd.Timestamp],
    min_new_weeks: int = 1,
    require_complete_weeks: bool = True,
) -> NewDataVerdict:
    """Decide whether the dataset has enough new data to justify a retrain.

    The dataset store is where the Airflow data pipeline writes labeled
    transactions. If there is no new data since the champion was trained,
    there is no point retraining.

    Args:
        dataset_last_date: Most recent timestamp in the S3 dataset store.
        champion_last_date: The champion model's training data cutoff date.
        min_new_weeks: Minimum number of new weeks required to trigger retrain.
        require_complete_weeks: Only count complete weeks past the champion date.

    Returns:
        NewDataVerdict with the decision and explanation.
    """
    if dataset_last_date is None:
        return NewDataVerdict(
            False, None, champion_last_date, 0,
            "No data in the dataset store. Run the data ingestion pipeline first.",
        )

    dataset_last_date = pd.Timestamp(dataset_last_date)

    if champion_last_date is None:
        # No champion exists yet. This is the first retrain (or first training).
        return NewDataVerdict(
            True, dataset_last_date, None, 1,
            "No champion yet. This will be the first model registration.",
        )

    champion_last_date = pd.Timestamp(champion_last_date)

    if dataset_last_date <= champion_last_date:
        return NewDataVerdict(
            False, dataset_last_date, champion_last_date, 0,
            f"Dataset last date {dataset_last_date.date()} is not newer than "
            f"champion's training data date {champion_last_date.date()}. "
            f"No new data to train on.",
        )

    # Count how many complete weeks have passed
    new_weeks = _count_complete_weeks(dataset_last_date, champion_last_date)

    if new_weeks < min_new_weeks:
        return NewDataVerdict(
            False, dataset_last_date, champion_last_date, new_weeks,
            f"Only {new_weeks} complete week(s) of new data since champion "
            f"({champion_last_date.date()}). Need at least {min_new_weeks}.",
        )

    return NewDataVerdict(
        True, dataset_last_date, champion_last_date, new_weeks,
        f"{new_weeks} new week(s) of data since champion "
        f"({champion_last_date.date()}). Proceeding with retrain.",
    )


def _count_complete_weeks(
    later: pd.Timestamp,
    earlier: Optional[pd.Timestamp],
) -> int:
    """Count whole weeks between two dates."""
    if earlier is None or later <= earlier:
        return 0

    days_diff = (later - earlier).days
    weeks = days_diff // 7
    return max(0, weeks)


# ============================================================
# 2. PERFORMANCE GATE
# ============================================================

def check_performance(
    train_result: dict[str, Any],
    config,
) -> PerformanceVerdict:
    """Check if the newly trained candidate clears the performance gates.

    The candidate must:
    1. Exceed minimum average precision threshold
    2. Exceed minimum ROC AUC threshold
    3. Not degrade too much compared to the current champion

    Args:
        train_result: The dict returned by training.train().
        config: RetrainConfig object with threshold values.

    Returns:
        PerformanceVerdict with the decision and explanation.
    """
    metrics = train_result.get("metrics", {})
    champion_metrics = train_result.get("champion_metrics")

    avg_precision = metrics.get("average_precision", 0)
    roc_auc = metrics.get("roc_auc", 0)

    # Check minimum thresholds
    if avg_precision < config.min_avg_precision:
        return PerformanceVerdict(
            False,
            f"Candidate average precision ({avg_precision:.4f}) is below "
            f"minimum threshold ({config.min_avg_precision}).",
            avg_precision, config.min_avg_precision, config.min_avg_precision,
        )

    if roc_auc < config.min_roc_auc:
        return PerformanceVerdict(
            False,
            f"Candidate ROC AUC ({roc_auc:.4f}) is below "
            f"minimum threshold ({config.min_roc_auc}).",
            roc_auc, config.min_roc_auc, config.min_roc_auc,
        )

    # Check degradation against champion (if champion exists)
    if champion_metrics:
        champion_avg_precision = champion_metrics.get("average_precision", 0)
        if champion_avg_precision > 0:
            degradation_pct = (
                (champion_avg_precision - avg_precision) / champion_avg_precision * 100
            )
            if degradation_pct > config.max_degradation_vs_champion_pct:
                return PerformanceVerdict(
                    False,
                    f"Candidate average precision ({avg_precision:.4f}) is "
                    f"{degradation_pct:.1f}% worse than champion "
                    f"({champion_avg_precision:.4f}). Max allowed degradation: "
                    f"{config.max_degradation_vs_champion_pct}%.",
                    avg_precision, champion_avg_precision,
                    config.max_degradation_vs_champion_pct,
                )

    return PerformanceVerdict(
        True,
        f"Candidate passed all gates. Average precision: {avg_precision:.4f}, "
        f"ROC AUC: {roc_auc:.4f}.",
        avg_precision, roc_auc, None,
    )
