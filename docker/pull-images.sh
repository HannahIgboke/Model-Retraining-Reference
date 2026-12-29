#!/bin/bash
# pull-images.sh
# Pull Docker images one at a time with retries.
# This is more reliable in Codespaces where Docker pull limits apply.
# Note: minio/minio:latest requires Docker Hub login.
#       Run 'docker login' first if you get pull access denied errors.

set -eu

IMAGES=(
    "postgres:16-alpine"
    "elestio/minio:latest"
    "ghcr.io/mlflow/mlflow:v2.17.0"
    "prefecthq/prefect:3.7.4-python3.11"
    "apache/airflow:2.10.0-python3.11"
)

for image in "${IMAGES[@]}"; do
    echo "Pulling $image..."
    for attempt in 1 2 3 4 5; do
        if docker pull "$image" 2>/dev/null; then
            echo "  Done."
            break
        else
            echo "  Attempt $attempt failed. Retrying in 5 seconds..."
            sleep 5
        fi
    done
    echo ""
done

# Build custom images
echo "Building custom MLflow image..."
docker build -t mlflow-custom:latest -f Dockerfile.mlflow .

echo "All images pulled and built successfully!"
