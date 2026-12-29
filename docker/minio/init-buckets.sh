#!/bin/sh

# Wait for MinIO to be ready
sleep 2

# Set up mc alias
mc alias set local http://localhost:9000 minioadmin minioadmin

# Create buckets
mc mb local/mlflow-artifacts --ignore-existing
mc mb local/fraud-dataset --ignore-existing
mc mb local/model-artifacts --ignore-existing

# Set bucket policies (public read for artifacts if needed)
mc anonymous set download local/mlflow-artifacts
mc anonymous set download local/fraud-dataset

echo "MinIO buckets created successfully."
