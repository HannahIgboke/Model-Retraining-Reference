# fraud_detection

Model card and run guide for the BekeKudiPay fraud detection job. This folder
is a self-contained model job: everything the platform needs to train, serve,
and retrain the model is declared here, with `model-config.yml` as the single
source of truth.

CI-01 requires this README, so every model job documents itself the same way.

## What this model does

Flags likely-fraudulent transactions. Training compares an XGBoost model
against a logistic regression baseline and registers whichever wins on average
precision as the `candidate` in the MLflow Model Registry. A human reviews the
candidate and promotes it to `champion`. Nothing auto-promotes.

## Layout

| File | Purpose |
|---|---|
| `model-config.yml` | Single source of truth: data, model, serving contract, retraining policy |
| `main.py` | Entry point. Dispatches on `--mode` / `JOB_MODE`: `train`, `predict`, `retrain` |
| `training.py` | Trains the models, logs to MLflow, registers the winner as `candidate` |
| `features.py` | Feature engineering. The one place the feature set is defined |
| `predict.py` | Loads the `champion` and scores transactions |
| `dataset_store.py` | Reads the labeled parquet dataset from S3 |
| `retrain/` | Retrain orchestration, new-data and performance gates, notification config |

## Modes

```bash
# Train a new model and register it as the candidate
python main.py --mode train

# Score transactions with the current champion
python main.py --mode predict

# Run the retrain flow (check for new data, train if enough, notify)
python main.py --mode retrain
```

## Schedules

- **Data ingestion** (handled by the Airflow pipeline, not this job) writes a
  new week of labeled transactions to S3 every Sunday at 02:00 Africa/Lagos.
- **Retraining** fires every Monday at 06:00 Africa/Lagos. The new-data gate
  requires two complete new weeks before it actually retrains, so a real
  retrain lands every other Monday. The schedule triggers, the gate decides.

## Promotion

The retrain pipeline registers a `candidate` and notifies the owning team. It
never writes the `champion` alias. A human reviews the candidate in MLflow and
promotes it when satisfied, and serving picks up the new champion on its next
load.
