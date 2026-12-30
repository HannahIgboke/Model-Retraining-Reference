"""
Dynamic runner for Prefect deployments.
Called by the Prefect worker when a flow run is triggered.
"""
import os
import sys
import subprocess
from pathlib import Path

from prefect import flow, task


@task
def run_training(job_dir: str):
    """Run the training script for the given job directory."""
    print(f"Running training in: {job_dir}")
    
    # Set environment variables for Docker networking
    env = os.environ.copy()
    env["MLFLOW_TRACKING_URI"] = env.get("MLFLOW_TRACKING_URI", "http://mlflow:5000")
    env["MLFLOW_S3_ENDPOINT_URL"] = env.get("MLFLOW_S3_ENDPOINT_URL", "http://minio:9000")
    
    # Run main.py with mode=retrain (or train for initial training)
    mode = env.get("JOB_MODE", "train")
    main_py = Path(job_dir) / "main.py"
    
    if not main_py.exists():
        raise FileNotFoundError(f"main.py not found in {job_dir}")
    
    result = subprocess.run(
        [sys.executable, str(main_py), "--mode", mode],
        env=env,
        cwd=str(Path(job_dir)),
        capture_output=False,
        text=True,
    )
    
    if result.returncode != 0:
        raise RuntimeError(f"Training failed with exit code {result.returncode}")
    
    print("Training completed successfully")
    return {"returncode": result.returncode}


@flow(name="model-retrain")
def dynamic_runner(folder: str):
    """Prefect flow entrypoint that runs the model training."""
    print(f"Starting model retrain flow for: {folder}")
    
    # Extract the job path from the folder reference
    # Format: <repo_url>#jobs/<job_name>
    if "#" in folder:
        job_name = folder.split("#")[-1]
    else:
        job_name = folder
    
    # Resolve the job directory
    # In production, this would clone the repo. In dev, use the mounted workspace.
    possible_paths = [
        Path(f"/workspaces/Model-Retraining-Reference/{job_name}"),
        Path(f"/workspaces/Model-Retraining-Reference/model-jobs/{job_name}"),
        Path(f"/workspaces/Model-Retraining-Reference/{job_name.replace('jobs/', 'model-jobs/jobs/')}"),
    ]
    
    job_dir = None
    for p in possible_paths:
        if p.exists() and (p / "main.py").exists():
            job_dir = p
            break
    
    if job_dir is None:
        raise FileNotFoundError(f"Could not find job directory for {folder}")
    
    print(f"Job directory resolved to: {job_dir}")
    
    result = run_training(str(job_dir))
    print(f"Flow completed: {result}")
    return result


if __name__ == "__main__":
    # For testing: run the flow directly
    dynamic_runner(folder="jobs/fraud_detection")
