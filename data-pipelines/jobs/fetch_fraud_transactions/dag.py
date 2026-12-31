"""
Airflow DAG: fetch_fraud_transactions

This DAG runs weekly and checks the BekeKudiPay PostgreSQL database for
newly labeled fraud transactions. It fetches any transactions that have
been labeled since the last fetch and writes them to the S3 parquet store.

This DAG is responsible ONLY for data ingestion. It does not trigger
training or retraining. The separation ensures that:
- Data ingestion can fail independently of model retraining
- Credentials for the database are scoped to this pipeline only
- The retrain pipeline never needs direct database access

Schedule: Every Sunday at 02:00 (Africa/Lagos)
"""

from datetime import timedelta
import os
import sys

import pandas as pd
import pendulum

from airflow import DAG
from airflow.operators.python import PythonOperator

# Add the job directory to the Python path
JOB_DIR = os.path.dirname(os.path.abspath(__file__))
JOB_FILES_DIR = os.path.join(JOB_DIR, "job_files")
if JOB_DIR not in sys.path:
    sys.path.insert(0, JOB_DIR)
if JOB_FILES_DIR not in sys.path and os.path.isdir(JOB_FILES_DIR):
    sys.path.insert(0, JOB_FILES_DIR)

default_args = {
    "owner": "mlops",
    "depends_on_past": False,
    "email_on_failure": True,
    "email_on_retry": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
}


def fetch_and_store(**context):
    """Main function: fetch new transactions from the database and store them."""
    from database_client import DatabaseClient, load_config
    from dataset_store import DatasetStore

    # Config could be in JOB_DIR or JOB_FILES_DIR
    config_path = os.path.join(JOB_DIR, "job_files", "config.yml")
    if not os.path.isfile(config_path):
        config_path = os.path.join(JOB_DIR, "config.yml")
    config = load_config(config_path)
    db = DatabaseClient(config)
    store = DatasetStore(config)

    # 1. Check when we last fetched
    last_fetch = db.get_last_fetch_date()
    print(f"Last fetch timestamp: {last_fetch}")

    # 2. Fetch new transactions
    df = db.fetch_new_transactions(last_fetch)
    print(f"Fetched {len(df)} new transactions")

    if df.empty:
        print("No new transactions to store. Skipping.")
        return

    # 3. Determine the partition key and file name
    min_ts = df["timestamp"].min()
    max_ts = df["timestamp"].max()
    ts = pd.to_datetime(df["timestamp"].iloc[0])
    week_num = ts.isocalendar().week
    year = ts.year
    month = ts.month
    key = f"transactions/week_{week_num}_{year}_{month:02d}.parquet"
    print(f"Writing to: {key}")

    # 4. Write to the parquet store
    store.write_parquet(df, key)
    print(f"Wrote {len(df)} rows to {key}")

    # 5. Record the fetch
    db.update_fetch_log(max_ts.to_pydatetime(), len(df))
    print(f"Fetch logged. Fetched up to {max_ts}")

    # 6. Print summary
    n_fraud = df["is_fraud"].sum()
    print(f"  Transactions: {len(df)}")
    print(f"  Fraud cases: {n_fraud} ({n_fraud/len(df)*100:.2f}%)")
    print(f"  Date range: {min_ts} to {max_ts}")


with DAG(
    dag_id="fetch_fraud_transactions",
    default_args=default_args,
    description="Fetch newly labeled fraud transactions from BekeKudiPay DB to S3",
    schedule_interval="0 2 * * 0",          # Every Sunday at 02:00 (Africa/Lagos)
    start_date=pendulum.datetime(2026, 1, 1, tz="Africa/Lagos"),
    catchup=False,
    tags=["bekekudipay", "data-ingestion"],
) as dag:

    fetch_data = PythonOperator(
        task_id="fetch_and_store_transactions",
        python_callable=fetch_and_store,
        provide_context=True,
    )
