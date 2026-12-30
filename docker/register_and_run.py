"""
Register the retrain deployment in Prefect and trigger a run.
Run this inside the Docker network (e.g., on the prefect-worker container).
"""
import os
import sys
import json

# Add the scripts directory to the path
sys.path.insert(0, "/workspaces/Model-Retraining-Reference/ci-cd-checks/scripts")

from prefect import flow, task
from prefect.client.orchestration import get_client
from prefect.deployments import Deployment
from prefect.filesystems import LocalFileSystem
import subprocess
from pathlib import Path


MODEL_DIR = "/workspaces/Model-Retraining-Reference/model-jobs/jobs/fraud_detection"
SCRIPTS_DIR = "/workspaces/Model-Retraining-Reference/ci-cd-checks/scripts"


@task
def run_training():
    """Run the training script."""
    env = os.environ.copy()
    env["MLFLOW_TRACKING_URI"] = env.get("MLFLOW_TRACKING_URI", "http://mlflow:5000")
    env["MLFLOW_S3_ENDPOINT_URL"] = env.get("MLFLOW_S3_ENDPOINT_URL", "http://minio:9000")
    env["AWS_ACCESS_KEY_ID"] = "minioadmin"
    env["AWS_SECRET_ACCESS_KEY"] = "minioadmin"
    env["JOB_MODE"] = "train"

    result = subprocess.run(
        [sys.executable, f"{MODEL_DIR}/main.py", "--mode", "train"],
        env=env,
        cwd=MODEL_DIR,
        capture_output=False,
    )

    if result.returncode != 0:
        raise RuntimeError(f"Training failed with exit code {result.returncode}")
    return {"status": "success", "returncode": result.returncode}


@flow(name="model-retrain")
def training_flow():
    """Prefect flow that trains the model."""
    print("=" * 60)
    print("PREFECT FLOW: Model Retraining")
    print("=" * 60)
    result = run_training()
    print(f"Flow completed: {result}")
    return result


if __name__ == "__main__":
    # Create the deployment
    deployment = Deployment.build_from_flow(
        flow=training_flow,
        name="fraud-detection-retrain",
        work_pool_name="process-pool",
        path=SCRIPTS_DIR,
    )
    deployment.apply()
    print(f"Deployment created: {deployment.name}")
    
    # Trigger a run
    print("\nTriggering a flow run...")
    training_flow()
