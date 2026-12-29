"""
Dataset store for reading/writing fraud transaction data to S3-compatible storage.
This is the standard interface that both the data ingestion pipeline and the
retrain pipeline use to access the training dataset.
"""

import os
import io
import yaml
from typing import Optional, List
import pandas as pd
import boto3
from botocore.config import Config


def load_config(path: str = "config.yml") -> dict:
    with open(path, "r") as f:
        return yaml.safe_load(f)


class DatasetStore:
    """Reads and writes partitioned fraud transaction data to S3-compatible storage.

    Data is stored as parquet files, partitioned by week:
        fraud-dataset/transactions/week_51_2026_12.parquet
        fraud-dataset/transactions/week_52_2026_12.parquet
        ...

    The retrain pipeline can load the full dataset or only data newer than
    a given timestamp, enabling efficient incremental retraining.
    """

    def __init__(self, config: dict):
        dest = config["destination"]
        self.bucket = os.environ.get("DATASETS_S3_BUCKET", dest["bucket"])
        self.prefix = dest["prefix"]
        self.endpoint_url = os.environ.get(
            "MLFLOW_S3_ENDPOINT_URL",
            "http://minio:9000",
        )
        self.access_key = os.environ.get("AWS_ACCESS_KEY_ID", "minioadmin")
        self.secret_key = os.environ.get("AWS_SECRET_ACCESS_KEY", "minioadmin")
        self.config = config

    def _client(self):
        return boto3.client(
            "s3",
            endpoint_url=self.endpoint_url,
            aws_access_key_id=self.access_key,
            aws_secret_access_key=self.secret_key,
            config=Config(retries={"max_attempts": 3}),
        )

    def write_parquet(self, df: pd.DataFrame, key: str):
        """Write a DataFrame as a parquet file to S3."""
        client = self._client()
        buf = io.BytesIO()
        df.to_parquet(buf, index=False, engine="pyarrow")
        buf.seek(0)
        client.put_object(Bucket=self.bucket, Key=key, Body=buf.getvalue())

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
        """Load the entire dataset from S3 by concatenating all parquet files."""
        client = self._client()
        keys = self.list_files()
        if not keys:
            return pd.DataFrame()

        frames = []
        for key in keys:
            obj = client.get_object(Bucket=self.bucket, Key=key)
            df = pd.read_parquet(io.BytesIO(obj["Body"].read()))
            frames.append(df)

        combined = pd.concat(frames, ignore_index=True)
        return combined.sort_values("timestamp").reset_index(drop=True)

    def load_since(self, since_timestamp) -> pd.DataFrame:
        """Load only data newer than a given timestamp.

        This is more efficient for incremental loads, though for simplicity
        we load all files and filter. In a production system with many files,
        you would use partition pruning.
        """
        df = self.load_all()
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        return df[df["timestamp"] > since_timestamp].reset_index(drop=True)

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
            return {"rows": 0, "fraud_cases": 0, "fraud_rate": 0, "date_range": "empty"}
        return {
            "rows": len(df),
            "fraud_cases": int(df["is_fraud"].sum()),
            "fraud_rate": round(float(df["is_fraud"].mean() * 100), 2),
            "date_range": f"{df['timestamp'].min()} to {df['timestamp'].max()}",
        }
