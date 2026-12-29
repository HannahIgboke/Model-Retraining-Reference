"""
BekeKudiPay Fraud Data Generator

Generates 6 months of realistic transaction data with evolving fraud patterns.
Each month has a different fraud profile to simulate how fraudsters adapt their
methods over time, making weekly retraining valuable.

BekeKudiPay ("Pocket Money Pay") is a fictional payment processing company
serving merchants across West Africa.

Output:
    - PostgreSQL database 'bekekudipay_db' with a 'transactions' table
    - Parquet files written to MinIO under fraud-dataset/transactions/
      (one file per month for the initial seed)
"""

import os
import random
import string
from datetime import datetime, timedelta, date
import pandas as pd
import numpy as np
import psycopg2
import boto3
import io
import json

# ============================================================
# CONFIGURATION
# ============================================================
PG_HOST = os.environ.get("PG_HOST", "postgres")
PG_PORT = int(os.environ.get("PG_PORT", 5432))
PG_USER = os.environ.get("PG_USER", "postgres")
PG_PASSWORD = os.environ.get("PG_PASSWORD", "postgres")
PG_DATABASE = os.environ.get("PG_DATABASE", "bekekudipay_db")

MINIO_ENDPOINT = os.environ.get("MINIO_ENDPOINT", "http://minio:9000")
MINIO_ACCESS_KEY = os.environ.get("MINIO_ACCESS_KEY", "minioadmin")
MINIO_SECRET_KEY = os.environ.get("MINIO_SECRET_KEY", "minioadmin")
FRAUD_BUCKET = "fraud-dataset"
TRANSACTIONS_PREFIX = "transactions"

# Number of months of data to generate
NUM_MONTHS = 6

# Average transactions per day
AVG_TRANSACTIONS_PER_DAY = 2000

# Base fraud rate (overall)
BASE_FRAUD_RATE = 0.035

# Merchants
MERCHANT_CATEGORIES = [
    "retail", "food", "electronics", "travel", "grocery",
    "entertainment", "healthcare", "transport", "utilities", "fashion"
]

# Cities (West African)
CITIES = [
    "Lagos", "Accra", "Abidjan", "Dakar", "Abuja",
    "Kumasi", "Ouagadougou", "Bamako", "Cotonou", "Port Harcourt"
]


# ============================================================
# FRAUD PATTERNS PER MONTH
# ============================================================
# Each month defines a fraud profile with different weights for various
# fraud indicators. This simulates how fraudsters change tactics over time.
MONTHLY_FRAUD_PATTERNS = {
    1: {  # Month 1: Simple large-transaction fraud
        "name": "Large Transaction Spike",
        "description": "Fraudsters target high-value transactions at unusual hours",
        "high_amount_weight": 0.8,
        "night_hour_weight": 0.7,
        "mid_amount_weight": 0.1,
        "weekend_weight": 0.2,
        "new_account_weight": 0.6,
        "long_tenure_weight": 0.1,
        "velocity_weight": 0.1,
        "foreign_txn_weight": 0.3,
        "base_fraud_rate": 0.030,
    },
    2: {  # Month 2: Mid-range transactions, fraudsters get smarter
        "name": "Mid-Range Creep",
        "description": "Fraudsters switch to mid-range amounts to avoid detection",
        "high_amount_weight": 0.3,
        "night_hour_weight": 0.5,
        "mid_amount_weight": 0.7,
        "weekend_weight": 0.3,
        "new_account_weight": 0.4,
        "long_tenure_weight": 0.2,
        "velocity_weight": 0.2,
        "foreign_txn_weight": 0.4,
        "base_fraud_rate": 0.032,
    },
    3: {  # Month 3: Weekend and travel fraud
        "name": "Weekend Travel Fraud",
        "description": "Fraudsters exploit weekends and travel merchants",
        "high_amount_weight": 0.2,
        "night_hour_weight": 0.3,
        "mid_amount_weight": 0.5,
        "weekend_weight": 0.8,
        "new_account_weight": 0.3,
        "long_tenure_weight": 0.3,
        "velocity_weight": 0.3,
        "foreign_txn_weight": 0.6,
        "base_fraud_rate": 0.035,
    },
    4: {  # Month 4: Account takeover (high tenure accounts targeted)
        "name": "Account Takeover",
        "description": "Fraudsters compromise established accounts with long tenure",
        "high_amount_weight": 0.5,
        "night_hour_weight": 0.4,
        "mid_amount_weight": 0.4,
        "weekend_weight": 0.4,
        "new_account_weight": 0.1,
        "long_tenure_weight": 0.8,
        "velocity_weight": 0.5,
        "foreign_txn_weight": 0.5,
        "base_fraud_rate": 0.038,
    },
    5: {  # Month 5: Velocity attack (many small transactions quickly)
        "name": "Velocity Attack",
        "description": "Fraudsters use rapid small transactions to fly under the radar",
        "high_amount_weight": 0.1,
        "night_hour_weight": 0.2,
        "mid_amount_weight": 0.2,
        "weekend_weight": 0.5,
        "new_account_weight": 0.2,
        "long_tenure_weight": 0.5,
        "velocity_weight": 0.9,
        "foreign_txn_weight": 0.3,
        "base_fraud_rate": 0.040,
    },
    6: {  # Month 6: Diverse patterns (mixture of all previous)
        "name": "Pattern Diversification",
        "description": "Fraudsters blend multiple techniques",
        "high_amount_weight": 0.4,
        "night_hour_weight": 0.4,
        "mid_amount_weight": 0.5,
        "weekend_weight": 0.5,
        "new_account_weight": 0.3,
        "long_tenure_weight": 0.4,
        "velocity_weight": 0.5,
        "foreign_txn_weight": 0.5,
        "base_fraud_rate": 0.042,
    },
}


# ============================================================
# CUSTOMER GENERATION
# ============================================================
def generate_customers(n_customers=15000):
    """Generate a pool of customers with stable attributes."""
    customers = []
    for i in range(n_customers):
        customer_id = f"CUST_{i:06d}"
        age = int(np.random.normal(35, 12))
        age = max(18, min(75, age))
        tenure_days = int(np.random.exponential(365))
        tenure_days = max(1, min(1800, tenure_days))
        avg_transaction = max(500, int(np.random.lognormal(8, 0.8)))
        city = random.choice(CITIES)
        previous_fraud_alerts = int(np.random.poisson(0.3))
        account_verified = random.random() > 0.15

        customers.append({
            "customer_id": customer_id,
            "age": age,
            "tenure_days": tenure_days,
            "avg_transaction": avg_transaction,
            "city": city,
            "previous_fraud_alerts": previous_fraud_alerts,
            "account_verified": account_verified,
        })
    return customers


# ============================================================
# TRANSACTION GENERATION
# ============================================================
def generate_transaction_id():
    """Generate a unique transaction ID."""
    prefix = "TXN"
    timestamp = datetime.now().strftime("%y%m%d%H%M%S")
    suffix = "".join(random.choices(string.ascii_uppercase + string.digits, k=6))
    return f"{prefix}_{timestamp}_{suffix}"


def calculate_fraud_probability(txn, customer, pattern, customer_velocity):
    """Calculate fraud probability based on transaction features and current pattern.

    Each month's pattern assigns different weights to different fraud indicators,
    simulating how fraudsters change their methods over time.
    """
    score = 0.0
    reasons = []

    # 1. Amount-based indicators
    amount = txn["amount"]
    if amount > 200000 and txn["merchant_category"] in ("electronics", "travel"):
        score += pattern["high_amount_weight"] * 0.4
        reasons.append("high_amount_luxury")
    elif amount > 100000:
        score += pattern["high_amount_weight"] * 0.3
        reasons.append("high_amount")
    elif 30000 <= amount <= 80000:
        score += pattern["mid_amount_weight"] * 0.25
        reasons.append("mid_range_amount")

    # 2. Time-based indicators
    hour = txn["transaction_hour"]
    if hour < 5 or hour > 23:
        score += pattern["night_hour_weight"] * 0.2
        reasons.append("unusual_hour")

    if txn["is_weekend"]:
        score += pattern["weekend_weight"] * 0.2
        reasons.append("weekend_txn")

    # 3. Customer-based indicators
    if customer["tenure_days"] < 30:
        score += pattern["new_account_weight"] * 0.25
        reasons.append("new_account")
    elif customer["tenure_days"] > 500:
        score += pattern["long_tenure_weight"] * 0.2
        reasons.append("established_account_misuse")

    if customer["previous_fraud_alerts"] > 2:
        score += 0.3
        reasons.append("prior_fraud_history")

    # 4. Location-based indicators
    if txn["city"] != customer["city"]:
        score += 0.15
        reasons.append("city_mismatch")

    if txn["merchant_category"] == "travel" and customer["city"] not in ("Lagos", "Accra"):
        score += pattern["foreign_txn_weight"] * 0.15
        reasons.append("travel_merchant")

    # 5. Velocity indicators
    cust_key = customer["customer_id"]
    if cust_key in customer_velocity:
        recent_count = customer_velocity[cust_key]["count"]
        if recent_count > 5:
            score += pattern["velocity_weight"] * 0.25
            reasons.append("high_velocity")
        if amount < 10000 and recent_count > 3:
            score += pattern["velocity_weight"] * 0.15
            reasons.append("small_txn_velocity")

    # 6. Amount vs customer average
    if amount > customer["avg_transaction"] * 3:
        score += 0.2
        reasons.append("amount_outlier")

    # 7. Unverified account
    if not customer["account_verified"] and amount > 50000:
        score += 0.15
        reasons.append("unverified_high_amount")

    # Clamp and apply base fraud rate
    base = pattern["base_fraud_rate"]
    score = min(score, 0.95)
    prob = base + (1 - base) * score
    return min(prob, 0.98), reasons


def generate_month_data(year, month, customers, pattern):
    """Generate one month of transaction data.

    Each month has a specific fraud pattern that determines which
    transactions are likely to be fraudulent.
    """
    days_in_month = pd.Timestamp(year, month, 1).days_in_month
    transactions = []
    customer_velocity = {}
    transaction_id_counter = 0

    for day in range(1, days_in_month + 1):
        txn_date = date(year, month, day)
        is_weekend = txn_date.weekday() >= 5

        # Weekend multiplier (fewer transactions on weekends)
        day_mult = 0.6 if is_weekend else 1.1
        n_txns = max(500, int(np.random.poisson(AVG_TRANSACTIONS_PER_DAY * day_mult)))

        for _ in range(n_txns):
            customer = random.choice(customers)

            # Generate transaction time
            hour = int(np.random.beta(2, 1.8) * 24) if random.random() > 0.2 else int(np.random.beta(1.5, 1.5) * 24)
            hour = min(hour, 23)
            minute = random.randint(0, 59)
            second = random.randint(0, 59)
            txn_datetime = datetime(year, month, day, hour, minute, second)

            # Generate amount (log-normal distribution)
            amount = int(np.random.lognormal(8.5, 1.2))
            amount = max(100, min(5000000, amount))

            merchant = random.choice(MERCHANT_CATEGORIES)
            city = random.choice(CITIES)
            distance_from_home = max(0, int(np.random.exponential(10)))

            # Update velocity tracker
            if customer["customer_id"] not in customer_velocity:
                customer_velocity[customer["customer_id"]] = {
                    "count": 0,
                    "last_hour": txn_datetime,
                    "total_amount": 0,
                }
            vel = customer_velocity[customer["customer_id"]]
            vel["count"] += 1
            vel["total_amount"] += amount

            # Reset velocity if last transaction was more than 1 hour ago
            if (txn_datetime - vel["last_hour"]).total_seconds() > 3600:
                vel["count"] = 1

            vel["last_hour"] = txn_datetime

            txn = {
                "transaction_id": f"TXN_{year}{month:02d}{day:02d}_{transaction_id_counter:06d}",
                "timestamp": txn_datetime,
                "amount": amount,
                "merchant_category": merchant,
                "customer_id": customer["customer_id"],
                "customer_age": customer["age"],
                "customer_tenure_days": customer["tenure_days"],
                "transaction_hour": hour,
                "is_weekend": is_weekend,
                "city": city,
                "customer_city": customer["city"],
                "distance_from_home": distance_from_home,
                "previous_fraud_alerts": customer["previous_fraud_alerts"],
                "account_verified": customer["account_verified"],
            }

            prob, _ = calculate_fraud_probability(txn, customer, pattern, customer_velocity)
            txn["fraud_probability"] = round(prob, 4)
            txn["is_fraud"] = bool(random.random() < prob)

            transactions.append(txn)
            transaction_id_counter += 1

    return pd.DataFrame(transactions)


# ============================================================
# MAIN GENERATOR
# ============================================================
def main():
    np.random.seed(42)
    random.seed(42)

    print("=" * 60)
    print("BEKEKUDIPAY FRAUD DATA GENERATOR")
    print("=" * 60)
    print()

    # 1. Generate customer base
    print("Generating customer base...")
    customers = generate_customers(15000)
    print(f"  Created {len(customers)} customers")
    print()

    # 2. Compute start date (6 months ago from today's month start)
    today = date.today()
    start_month = today.month - NUM_MONTHS
    start_year = today.year
    if start_month <= 0:
        start_month += 12
        start_year -= 1

    all_transactions = []
    monthly_stats = []

    for i in range(NUM_MONTHS):
        month = start_month + i
        year = start_year
        if month > 12:
            month -= 12
            year += 1

        pattern = MONTHLY_FRAUD_PATTERNS.get(i + 1, MONTHLY_FRAUD_PATTERNS[1])

        print(f"Generating month {i+1}/{NUM_MONTHS}: {year}-{month:02d} "
              f"({pattern['name']})...")

        df = generate_month_data(year, month, customers, pattern)

        # Add month and week columns
        df["month"] = month
        df["year"] = year
        df["week_of_year"] = pd.to_datetime(df["timestamp"]).dt.isocalendar().week.astype(int)

        all_transactions.append(df)

        n_fraud = df["is_fraud"].sum()
        fraud_rate = n_fraud / len(df) * 100
        monthly_stats.append({
            "month": f"{year}-{month:02d}",
            "pattern": pattern["name"],
            "transactions": len(df),
            "fraud_cases": int(n_fraud),
            "fraud_rate_pct": round(fraud_rate, 2),
        })

        print(f"  Transactions: {len(df):,} | "
              f"Fraud cases: {n_fraud:,} ({fraud_rate:.2f}%)")
        print()

    # Combine all months
    all_df = pd.concat(all_transactions, ignore_index=True)
    total_fraud = all_df["is_fraud"].sum()
    print(f"Total dataset: {len(all_df):,} transactions | "
          f"{total_fraud:,} fraud cases "
          f"({total_fraud/len(all_df)*100:.2f}% rate)")
    print()

    # 3. Write to PostgreSQL
    print("Writing to PostgreSQL...")
    conn = psycopg2.connect(
        host=PG_HOST,
        port=PG_PORT,
        user=PG_USER,
        password=PG_PASSWORD,
        dbname=PG_DATABASE,
    )

    # Create transactions table
    create_table = """
    CREATE TABLE IF NOT EXISTS transactions (
        transaction_id VARCHAR(50) PRIMARY KEY,
        timestamp TIMESTAMP NOT NULL,
        amount DECIMAL(15, 2) NOT NULL,
        merchant_category VARCHAR(50) NOT NULL,
        customer_id VARCHAR(50) NOT NULL,
        customer_age INT,
        customer_tenure_days INT,
        transaction_hour INT,
        is_weekend BOOLEAN,
        city VARCHAR(100),
        customer_city VARCHAR(100),
        distance_from_home DECIMAL(10, 2),
        previous_fraud_alerts INT,
        account_verified BOOLEAN,
        fraud_probability DECIMAL(5, 4),
        is_fraud BOOLEAN NOT NULL,
        month INT,
        year INT,
        week_of_year INT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );

    CREATE INDEX IF NOT EXISTS idx_transactions_timestamp
        ON transactions (timestamp);
    CREATE INDEX IF NOT EXISTS idx_transactions_customer
        ON transactions (customer_id);
    CREATE INDEX IF NOT EXISTS idx_transactions_fraud
        ON transactions (is_fraud);
    CREATE INDEX IF NOT EXISTS idx_transactions_week
        ON transactions (year, week_of_year);
    """
    with conn.cursor() as cur:
        cur.execute(create_table)
    conn.commit()

    # Insert data in batches
    batch_size = 5000
    total_rows = len(all_df)
    inserted = 0

    cols = [
        "transaction_id", "timestamp", "amount", "merchant_category",
        "customer_id", "customer_age", "customer_tenure_days", "transaction_hour",
        "is_weekend", "city", "customer_city", "distance_from_home",
        "previous_fraud_alerts", "account_verified", "fraud_probability",
        "is_fraud", "month", "year", "week_of_year",
    ]

    insert_sql = f"""
    INSERT INTO transactions ({', '.join(cols)})
    VALUES ({', '.join(['%s'] * len(cols))})
    ON CONFLICT (transaction_id) DO NOTHING
    """

    with conn.cursor() as cur:
        for start in range(0, total_rows, batch_size):
            batch = all_df.iloc[start:start + batch_size]
            values = [
                tuple(
                    row[c].item() if hasattr(row[c], "item") else row[c]
                    for c in cols
                )
                for _, row in batch.iterrows()
            ]
            cur.executemany(insert_sql, values)
            conn.commit()
            inserted += len(batch)
            print(f"  Inserted {inserted:,} / {total_rows:,}")
    conn.close()
    print()

    # 4. Write monthly parquet files to MinIO
    print("Writing parquet files to MinIO...")
    s3 = boto3.client(
        "s3",
        endpoint_url=MINIO_ENDPOINT,
        aws_access_key_id=MINIO_ACCESS_KEY,
        aws_secret_access_key=MINIO_SECRET_KEY,
    )

    for i, df in enumerate(all_transactions):
        month = start_month + i
        year = start_year
        if month > 12:
            month -= 12
            year += 1

        key = f"{TRANSACTIONS_PREFIX}/week_{df['week_of_year'].iloc[0]}_{year}_{month:02d}.parquet"

        buf = io.BytesIO()
        df.to_parquet(buf, index=False, engine="pyarrow")
        buf.seek(0)

        s3.put_object(Bucket=FRAUD_BUCKET, Key=key, Body=buf.getvalue())
        print(f"  Wrote {key} ({len(df):,} rows)")

    print()

    # 5. Print summary
    print("=" * 60)
    print("MONTHLY FRAUD SUMMARY")
    print("=" * 60)
    summary_df = pd.DataFrame(monthly_stats)
    print(summary_df.to_string(index=False))
    print()
    print(f"Total customers generated: {len(customers):,}")
    print(f"Total transactions: {len(all_df):,}")
    print(f"Total fraud cases: {total_fraud:,}")
    print(f"Overall fraud rate: {total_fraud/len(all_df)*100:.2f}%")
    print()
    print("Data generation complete!")


if __name__ == "__main__":
    main()
