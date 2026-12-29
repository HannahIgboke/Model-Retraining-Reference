"""
Dataset store for reading fraud transaction data from S3.

This is used by the training and retraining pipelines to load the labeled
transaction dataset. It mirrors the interface in the data-pipelines project,
but is focused on reading existing data (not writing new data from the DB).
"""

import os
import io
import yaml
from typing import Optional, List
import pandas as pd
import boto3
from botocore.config import Config


def load_model_config(path: str = "model-config.yml") -> dict:
    """Load the model configuration file."""
    if not os.path.exists(path):
        # Try looking in the job directory
        job_dir = os.path.dirname(os.path.abspath(__file__))
        path = os.path.join(job_dir, path)
    with open(path, "r") as f:
        return yaml.safe_load(f)


class FraudDatasetStore:
    """Reads fraud transaction data from S3-compatible storage.

    The data is organized as parquet files, partitioned by week:
        fraud-dataset/transactions/week_51_2026_12.parquet
        fraud-dataset/transactions/week_52_2026_12.parquet
        ...

    This class loads and assembles the data for training and retraining.
    """

    def __init__(self, config: Optional[dict] = None):
        if config is None:
            config = load_model_config()
        data_cfg = config["data"]

        self.bucket = os.environ.get(
            "DATASETS_S3_BUCKET",
            data_cfg.get("dataset_bucket", "fraud-dataset"),
        )
        self.prefix = data_cfg.get("dataset_prefix", "transactions")
        self.label_column = data_cfg.get("label_column", "is_fraud")

        self.endpoint_url = os.environ.get(
            "MLFLOW_S3_ENDPOINT_URL",
            "http://minio:9000",
        )
        self.access_key = os.environ.get("AWS_ACCESS_KEY_ID", "minioadmin")
        self.secret_key = os.environ.get("AWS_SECRET_ACCESS_KEY", "minioadmin")

    def _client(self):
        return boto3.client(
            "s3",
            endpoint_url=self.endpoint_url,
            aws_access_key_id=self.access_key,
            aws_secret_access_key=self.secret_key,
            config=Config(retries={"max_attempts": 3}),
        )

    def list_files(self) -> List[str]:
        """List all parquet files in the dataset store."""
        client = self._client()
        paginator = client.get_paginator("list_objects_v2")
        keys = []
        for page in paginator.paginate(Bucket=self.bucket, Prefix=f"{self.prefix}/"):
            for obj in page.get("Contents", []):
                if obj["Key"].endswith(".parquet"):
                    keys.append(obj["Key"])
        return sorted(keys)

    def load_all(self) -> pd.DataFrame:
        """Load the entire dataset from S3."""
        client = self._client()
        keys = self.list_files()
        if not keys:
            print("[WARNING] No data files found in the dataset store.")
            return pd.DataFrame()

        frames = []
        for key in keys:
            try:
                obj = client.get_object(Bucket=self.bucket, Key=key)
                df = pd.read_parquet(io.BytesIO(obj["Body"].read()))
                frames.append(df)
                print(f"  Loaded {key}: {len(df)} rows")
            except Exception as e:
                print(f"  [WARNING] Could not load {key}: {e}")

        if not frames:
            return pd.DataFrame()

        combined = pd.concat(frames, ignore_index=True)
        return combined.sort_values("timestamp").reset_index(drop=True)

    def get_latest_timestamp(self) -> Optional[pd.Timestamp]:
        """Get the most recent timestamp in the stored dataset."""
        df = self.load_all()
        if df.empty:
            return None
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        return df["timestamp"].max()

    def get_data_summary(self) -> dict:
        """Return a summary of the stored dataset."""
        df = self.load_all()
        if df.empty:
            return {"rows": 0, "fraud_cases": 0, "fraud_rate": 0.0, "date_range": "empty"}
        return {
            "rows": len(df),
            "fraud_cases": int(df[self.label_column].sum()),
            "fraud_rate": round(float(df[self.label_column].mean() * 100), 2),
            "date_range": f"{df['timestamp'].min()} to {df['timestamp'].max()}",
        }
