#!/bin/bash
set -e

# Create multiple databases for different services
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" <<-EOSQL
    CREATE DATABASE mlflow_db;
    CREATE DATABASE prefect_db;
    CREATE DATABASE airflow_db;
    CREATE DATABASE bekekudipay_db;
EOSQL

echo "Databases created successfully."
