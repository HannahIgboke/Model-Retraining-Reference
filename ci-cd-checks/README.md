# CI/CD Checks

This repository contains the shared CI/CD pipeline definitions and check
modules that are imported by all model team repositories. It is maintained
by the MLOps team.

## How It Works

Each model team repo imports these pipeline definitions with a single line
in their GitHub Actions workflow:

```yaml
name: ML Pipeline
on: [pull_request, push]

jobs:
  ci-checks:
    uses: mlops/ci-cd-checks/.github/workflows/ci.yml@main
```

This means teams inherit all CI checks without copying or maintaining them.

## CI Check Categories

| Code | Name | What It Validates |
|---|---|---|
| CI-01 | Minimum Requirements | Required files exist, no upward imports |
| CI-02 | Dependency Integrity | Pinned dependencies, clean install succeeds |
| CI-03 | Configuration | model-config.yml is well-formed and complete |
| CI-04 | Secrets & Security | No hardcoded credentials in code |
| CI-05 | Training Correctness | MLflow logging calls present (AST checked) |
| CI-06 | Serving Contract | Route configuration is valid |
| CI-07 | Execution Alignment | Job folder matches runner expectations |
| CI-08 | Retraining Readiness | Retrain mode, implementation, data source, no secrets |

## Running Locally

```bash
python checks/main.py --job-path jobs/fraud_detection --repo-root .
```
