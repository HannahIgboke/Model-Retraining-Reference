"""Fetch 5 months of data from Postgres to S3 for initial training."""
import os
import pandas as pd
import psycopg2
import boto3
import io

pg_conn = psycopg2.connect(
    host="localhost", port=5432,
    user="postgres", password="postgres",
    database="bekekudipay_db",
)

s3 = boto3.client(
    "s3",
    endpoint_url="http://localhost:9000",
    aws_access_key_id="minioadmin",
    aws_secret_access_key="minioadmin",
)

BUCKET = "fraud-dataset"
CUTOFF = "2026-11-01"

# Fetch June-October data
df = pd.read_sql("SELECT * FROM transactions WHERE timestamp < %s ORDER BY timestamp", pg_conn, params=(CUTOFF,))
print(f"Initial data: {len(df)} transactions ({df['timestamp'].min()} to {df['timestamp'].max()})")
print(f"Fraud: {df['is_fraud'].sum()} ({df['is_fraud'].sum()/len(df)*100:.2f}%)")

df["timestamp"] = pd.to_datetime(df["timestamp"])
df["year"] = df["timestamp"].dt.year
df["month"] = df["timestamp"].dt.month
df["week_of_year"] = df["timestamp"].dt.isocalendar().week.astype(int)

for (year, month, week), group in df.groupby(["year", "month", "week_of_year"]):
    key = f"transactions/week_{week}_{year}_{month:02d}.parquet"
    buf = io.BytesIO()
    group.to_parquet(buf, index=False)
    buf.seek(0)
    s3.put_object(Bucket=BUCKET, Key=key, Body=buf.getvalue())
    print(f"  {key}: {len(group)} rows")

print(f"\nDone! {len(df)} rows written to S3")

# Check remaining data in Postgres
remaining = pd.read_sql(
    "SELECT DATE_TRUNC('month', timestamp)::date as month, COUNT(*) as count FROM transactions WHERE timestamp >= %s GROUP BY 1 ORDER BY 1",
    pg_conn, params=(CUTOFF,))
print(f"\nRemaining in Postgres (for Airflow):")
for _, r in remaining.iterrows():
    print(f"  {r['month']}: {r['count']} transactions")
