"""
Database client for fetching transaction data from PostgreSQL.
Encapsulates all database-specific logic so the pipeline code
does not need to know about connection details.
"""

import os
from datetime import datetime, date
from typing import Optional
import pandas as pd
import psycopg2
import yaml


def load_config(path: str = "config.yml") -> dict:
    with open(path, "r") as f:
        return yaml.safe_load(f)


class DatabaseClient:
    """Handles all PostgreSQL interactions for the data ingestion pipeline."""

    def __init__(self, config: dict):
        source = config["source"]
        self.host = os.environ.get("DB_HOST", source["host"])
        self.port = int(os.environ.get("DB_PORT", source["port"]))
        self.database = os.environ.get("DB_DATABASE", source["database"])
        self.user = os.environ.get("DB_USER", "postgres")
        self.password = os.environ.get("DB_PASSWORD", "postgres")
        self.table = source["table"]
        self.conditions = source.get("conditions", {})
        self.config = config

    def _connect(self):
        return psycopg2.connect(
            host=self.host,
            port=self.port,
            dbname=self.database,
            user=self.user,
            password=self.password,
        )

    def get_last_fetch_date(self) -> Optional[datetime]:
        """Check the most recent timestamp in the existing data.

        Returns None if no data has been fetched yet (first run)."""
        conn = self._connect()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT MAX(fetched_until) FROM data_ingestion_log WHERE config = %s",
                            (self.table,))
                row = cur.fetchone()
                return row[0] if row and row[0] else None
        finally:
            conn.close()

    def update_fetch_log(self, fetched_until: datetime, rows_fetched: int):
        """Record a successful fetch in the ingestion log."""
        conn = self._connect()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO data_ingestion_log
                       (config, fetched_until, rows_fetched, fetched_at)
                       VALUES (%s, %s, %s, NOW())""",
                    (self.table, fetched_until, rows_fetched),
                )
                conn.commit()
        finally:
            conn.close()

    def fetch_new_transactions(self, last_fetch: Optional[datetime] = None) -> pd.DataFrame:
        """Fetch transactions that have been labeled since the last fetch.

        If last_fetch is None, fetches all transactions (initial backfill).
        """
        conn = self._connect()
        try:
            feature_cols = self.config["feature_columns"]
            label_col = self.config["label_column"]
            partition_col = self.config["partition_column"]

            select_cols = ["transaction_id", "timestamp"] + feature_cols + [label_col, partition_col]

            if last_fetch:
                query = f"""
                    SELECT {', '.join(select_cols)}
                    FROM {self.table}
                    WHERE timestamp > %s
                      AND {label_col} IS NOT NULL
                    ORDER BY timestamp ASC
                """
                df = pd.read_sql(query, conn, params=(last_fetch,))
            else:
                query = f"""
                    SELECT {', '.join(select_cols)}
                    FROM {self.table}
                    WHERE {label_col} IS NOT NULL
                    ORDER BY timestamp ASC
                """
                df = pd.read_sql(query, conn)

            return df
        finally:
            conn.close()

    def get_timestamp_range(self) -> tuple:
        """Get the min and max timestamps for the labeled data."""
        conn = self._connect()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT MIN(timestamp), MAX(timestamp) FROM {self.table} "
                    f"WHERE is_fraud IS NOT NULL"
                )
                return cur.fetchone()
        finally:
            conn.close()
