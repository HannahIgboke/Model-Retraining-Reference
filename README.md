# Model Retraining Pipeline Reference Implementation

This repository accompanies the article **"Building a Production-Grade Model Retraining Pipeline with CI/CD and Prefect"**. It contains a complete, runnable reference implementation of the patterns and architecture described in the article.

## The Scenario: BekeKudiPay Fraud Detection

**BekeKudiPay** ("Pocket Money Pay") is a fictional payment processing company serving merchants across West Africa. They process millions of transactions daily, and their fraud detection model needs regular retraining to keep up with evolving fraud tactics.

This repository shows how to build a production-grade retraining pipeline that:
1. **Decouples data collection from model retraining** (Airflow ingests data, Prefect retrains)
2. **Uses CI/CD gates to prove retraining code works** before it reaches production
3. **Auto-creates retrain schedules** from a declarative config file
4. **Keeps human oversight** in the promotion loop

## Architecture Overview

The system has four main flows that connect end to end. Each flow is described in its own diagram.

---

### Flow 1: Data Ingestion (Runs Weekly)

New transactions are labeled in the database after investigations are completed. Airflow picks them up and stores them in the parquet store.

```mermaid
flowchart LR
    DB[("PostgreSQL\nTransactions")]
    DAG["Airflow DAG\nfetch_fraud_transactions"]
    S3[("MinIO / S3\nParquet Store")]
    Label["Labeled Transactions\n(is_fraud = True/False)"]

    DB -->|"Weekly, Sunday 02:00"| DAG
    DAG -->|"Read new labeled rows"| DB
    DAG -->|"Write parquet files"| S3
    S3 -->|"Partitioned by week"| Label
```

---

### Flow 2: CI/CD Pipeline (Runs on Every PR and Merge)

When a model team opens a PR, CI checks validate the code. After merge, the pipeline submits a training job and registers the retrain schedule.

```mermaid
flowchart LR
    PR["Pull Request\nopened"]
    Checks["CI Checks\nCI-01 to CI-08"]
    Merge["Merge to main"]
    Submit["Submit to\nPrefect"]
    Schedule["Register Retrain\nSchedule"]
    Retrain["Retrain Deployment\n(cron on Prefect)"]

    PR --> Checks
    Checks -->|"All pass"| Merge
    Merge --> Submit
    Merge --> Schedule
    Schedule -->|"Creates cron deployment"| Retrain
```

---

### Flow 3: Training (Runs After Merge)

The Prefect flow run trains an XGBoost model on the full dataset and registers it in MLflow.

```mermaid
flowchart LR
    S3[("S3 Parquet Store")]
    Worker["Prefect Worker\nPod"]
    MLflow[("MLflow\nModel Registry")]
    Candidate["Candidate Model\n(alias: candidate)"]

    S3 -->|"Load full dataset"| Worker
    Worker -->|"Train XGBoost + LR"| Worker
    Worker -->|"Log metrics + model"| MLflow
    MLflow -->|"Register best"| Candidate
```

---

### Flow 4: Retrain (Fires Monday, Retrains Every Other Week)

The Prefect cron fires every Monday. It only retrains once two complete new weeks of data have landed, so a real retrain happens every other Monday. When it does, it notifies the model owner for review.

```mermaid
flowchart LR
    Cron["Cron: Monday 06:00\n(Africa/Lagos)"]
    Check["Check for\nNew Data"]
    Skip["Skip: not enough\nnew data"]
    Train["Retrain Model"]
    Notify["Notify Owner\nCandidate ready"]
    Review["Model Owner\nReviews in MLflow"]
    Champion["Promote to\nChampion"]
    Serve[("Serving\nreads champion")]

    Cron --> Check
    Check -->|"< 2 new weeks"| Skip
    Check -->|"2+ new weeks"| Train
    Train --> Notify
    Notify --> Review
    Review -->|"If satisfied"| Champion
    Champion -->|"Serving picks up"| Serve
```

---

### End-to-End Summary

Reading the four flows together gives the full picture:

1. **Data flows in weekly** (Flow 1)
2. **Code flows through CI/CD** when a team makes changes (Flow 2)
3. **A model is trained** after every merge (Flow 3)
4. **A retrain runs every other week** to keep the model current (Flow 4)

The data pipeline (Flow 1) and the retrain pipeline (Flow 4) never talk to each other directly. They both communicate through the S3 parquet store. This decoupling means:
- If the database is down, the retrain still works (it just sees no new data)
- If the retrain fails, the data pipeline keeps collecting data
- Different models can use different data sources without affecting each other

---

## Repository Structure

```
model-retraining-reference/
├── docker/                   # Docker Compose environment
│   ├── docker-compose.yml    # Postgres, MinIO, MLflow, Prefect, Airflow
│   ├── data-generator/       # Generates 6 months of BekeKudiPay fraud data
│   ├── postgres/             # Database initialization scripts
│   └── minio/                # S3 bucket initialization
├── data-pipelines/           # Data ingestion pipeline (Airflow)
│   └── jobs/fetch_fraud_transactions/
├── model-jobs/               # Model code repository
│   └── jobs/fraud_detection/ # The fraud detection model
│       ├── README.md         # Model card / how to run this job
│       ├── model-config.yml  # Single source of truth
│       ├── main.py           # Entry point (train/predict/retrain)
│       ├── training.py       # XGBoost + Logistic Regression training
│       ├── predict.py        # Prediction/serving
│       └── retrain/          # Retraining package
│           ├── run.py        # Retrain orchestration
│           ├── config.py     # Retrain configuration
│           ├── gates.py      # New-data + performance gates
│           └── notification_config.ini
├── ci-cd-checks/             # Shared CI/CD pipeline definitions
│   ├── checks/               # 8 CI check modules (CI-01 to CI-08)
│   └── scripts/              # Pipeline scripts
├── ml-platform/              # Platform documentation
│   └── docs/platform-setup.md
└── .github/workflows/        # GitHub Actions pipelines
    ├── pull-request.yml      # PR checks
    └── post-merge.yml        # Post-merge: submit, monitor, register
```

## Quick Start (GitHub Codespaces)

1. Open this repo in GitHub Codespaces
2. Pull the Docker images (one at a time to avoid rate limits):
   ```bash
   cd docker
   bash pull-images.sh
   ```
3. Start the environment:
   ```bash
   docker compose up -d
   ```
4. Verify everything is running:
   ```bash
   docker compose ps
   ```
5. Access the services:
   - MLflow UI: http://localhost:5000
   - Prefect UI: http://localhost:4200
   - Airflow UI: http://localhost:8080
   - MinIO Console: http://localhost:9001

## Running the Pipeline

### 1. Generate Fraud Data
The data generator runs automatically on startup. It creates 6 months of
BekeKudiPay transaction data with evolving fraud patterns.

### 2. Run the Data Ingestion Pipeline
Triggers the Airflow DAG to move data from Postgres to MinIO.

### 3. Train the Model
Submit a training run to Prefect (or run locally):
```bash
python model-jobs/jobs/fraud_detection/main.py --mode train
```

### 4. Set Up the Retrain Schedule
The post-merge pipeline automatically registers the retrain schedule.
Or run manually:
```bash
python ci-cd-checks/scripts/register-retrain-schedule.py \
    --job-path model-jobs/jobs/fraud_detection \
    --source-repo https://github.com/yourorg/model-retraining-reference
```

### 5. Run CI Checks Locally
```bash
python ci-cd-checks/checks/main.py --job-path model-jobs/jobs/fraud_detection
```

## Security Note

The docker-compose.yml file contains hardcoded credentials (postgres/postgres, minioadmin/minioadmin, etc.). This is intentional for this reference implementation. These are development-only credentials for a local environment that runs inside an isolated Codespaces container.

**Do not use these credentials in a production environment.** In production, you would:
- Use environment variables or Docker secrets for all credentials
- Use strong, randomly generated passwords
- Restrict network access to services
- Use a secrets manager (Vault, AWS Secrets Manager, etc.)

The companion article explains how to adapt these patterns to a production setup.

## Important Note About Repository Structure

In this reference implementation, all four components (ml-platform, ci-cd-checks, data-pipelines, model-jobs) live in a single repository for simplicity. **In a real work environment, these would be separate repositories**, each owned by the appropriate team:

- **ml-platform** - Managed by the MLOps team. Contains Prefect worker config, Kubernetes setup, MLflow configuration, and secret definitions.
- **ci-cd-checks** - Managed by the MLOps team. Contains the shared CI/CD pipeline definitions that all team repositories import. This repo is the single source of truth for CI/CD logic.
- **data-pipelines** - Managed by the MLOps team. Contains data ingestion jobs (Airflow DAGs) that fetch data from various sources and write to the S3 dataset store.
- **model-jobs** - Managed by individual model teams. Contains the model code, training logic, and retrain packages. Each model team has its own repository or folder structure.

To make this work across repositories, you need shared secrets and variables that are accessible to all repos. On **Bitbucket**, this is done with **workspace variables** (set once at the workspace level, inherited by all repos in that workspace). On **GitHub**, the equivalent is **organization secrets and variables** (set in Settings > Secrets and variables > Actions at the organization level) or **GitHub Environments** for environment-specific configuration. This avoids duplicating credentials across every team repo and ensures that updates to shared pipeline logic apply everywhere at once.
