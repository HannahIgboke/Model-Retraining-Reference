# MLOps Platform Setup

This document describes the infrastructure and services that the MLOps team
maintains to support the retraining pipeline. Model teams do not need to
modify these; they consume them through the shared CI/CD pipeline and the
runtime environment.

## 1. Prefect Server + Worker

A Prefect server manages flow definitions, deployments, and scheduling. A
Prefect worker executes flow runs by spinning up containers or pods.

**Prefect Server** is the control plane:
- Stores flow definitions and deployment configurations
- Runs a scheduler that fires cron-based deployments (like our weekly retrain)
- Provides an API for submitting and monitoring flow runs
- Hosts the UI for viewing runs and logs

**Prefect Worker** is the execution plane:
- Polls the server for scheduled or submitted runs
- Spins up a container or pod to run each flow
- Reports status back to the server
- Handles retries and cleanup

In production, you run one server and many workers. The server needs to be
available all the time. Workers can scale up and down based on demand.

In our local setup (docker-compose), both run in the same environment.

**Required environment variables:**
- `PREFECT_API_URL` - URL of the Prefect server API
- `PREFECT_API_TOKEN` - (optional) for authenticated access

## 2. MLflow Tracking Server + Model Registry

MLflow tracks experiments, metrics, and model versions. The backend store
uses PostgreSQL (not the default SQLite) so data persists across restarts.
The artifact store uses the S3-compatible object store (MinIO).

**Architecture:**
- MLflow Tracking Server: Runs as a web service, accessible at the
  `MLFLOW_TRACKING_URI` environment variable
- Backend Store: PostgreSQL (`mlflow_db`) for experiment and run metadata
- Artifact Store: MinIO (S3-compatible) for model binaries, plots, parquet files

**Environment variables injected into all runner pods:**
- `MLFLOW_TRACKING_URI` - URL of the MLflow server
- `MLFLOW_S3_ENDPOINT_URL` - URL of the S3-compatible object store
- `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` - S3 credentials

## 3. S3-Compatible Object Store (MinIO)

MinIO provides S3-compatible storage for:
- **Dataset store**: Parquet files of labeled transactions, organized by week
- **MLflow artifacts**: Model binaries, plots, and metadata

**Buckets:**
| Bucket | Purpose |
|---|---|
| `fraud-dataset` | Labeled transaction data (written by Airflow, read by Prefect/retrain) |
| `mlflow-artifacts` | MLflow model artifacts |
| `model-artifacts` | Additional model outputs |

## 4. PostgreSQL Database

PostgreSQL serves multiple purposes:
- **`bekekudipay_db`**: Source database with the `transactions` table (raw transaction data)
- **`mlflow_db`**: MLflow backend store for experiment metadata
- **`prefect_db`**: Prefect server state
- **`airflow_db`**: Airflow metadata

## 5. Airflow (Data Ingestion)

Airflow runs the data ingestion DAG that fetches new labeled transactions
from the source database and writes them to the S3 parquet store.

The DAG (`fetch_fraud_transactions`) runs weekly on Sunday at 02:00
(Africa/Lagos) and is responsible for keeping the dataset store up to date.
It needs credentials
to read from the source database but those are scoped to this pipeline only.

## 6. Kubernetes Runner Pool (Production)

In production, Prefect workers run as pods in a Kubernetes cluster. Each pod:
- Uses a base image with Python and common ML libraries
- Receives environment variables from Kubernetes Secrets:
  - Database credentials (read-only access for data fetching)
  - S3 credentials (read/write for the dataset store)
  - Git credentials (to clone model repositories)
  - MLflow configuration (tracking URI, S3 endpoint)
- Has network access to:
  - The internal database / data warehouse
  - The S3-compatible object store
  - Public package registries via proxy

## 7. Secrets Management

The following Kubernetes Secrets must exist and be referenced in the base job
template:

| Secret | Contents | Purpose |
|---|---|---|
| `db-credentials` | `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD` | Read access to source database |
| `s3-credentials` | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | Read/write to dataset store |
| `git-credentials` | `GIT_USERNAME`, `GIT_PASSWORD` | Clone model repositories at runtime |
| `notification-credentials` | `SMTP_PASSWORD`, `WEBHOOK_URL` | Email/chat notifications |

## 8. What Model Teams DONT Need to Worry About

- Setting up Prefect or MLflow
- Managing Kubernetes secrets
- Configuring runner pod images
- Network routing or proxy configuration
- Git credential rotation
- Database schema management
