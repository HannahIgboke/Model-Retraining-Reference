#!/usr/bin/env python3
"""
submit-model-job.py

Submits a model training job to Prefect. Called by the post-merge pipeline
for each changed job folder. Creates a flow run on the shared model-runner
deployment with the folder as a parameter.
"""

import argparse
import json
import os
import sys
from pathlib import Path

import yaml

# Prefect API client (simplified for the reference implementation)
# In production, this would use the Prefect Python client or REST API.


def load_model_config(job_path: str) -> dict:
    config_path = Path(job_path) / "model-config.yml"
    if not config_path.is_file():
        raise FileNotFoundError(f"model-config.yml not found in {job_path}")
    with open(config_path) as f:
        return yaml.safe_load(f)


def submit_flow_run(deployment_id: str, folder: str, job_name: str):
    """Submit a flow run to Prefect.

    In a real deployment, this would call the Prefect REST API:
        POST /deployments/{deployment_id}/create_flow_run

    For the reference implementation, we print what would be submitted.
    """
    run_name = f"{job_name}-{os.environ.get('GITHUB_RUN_ID', 'local')}"
    print(f"Submitting job to Prefect:")
    print(f"  Deployment: {deployment_id}")
    print(f"  Folder: {folder}")
    print(f"  Run name: {run_name}")
    print(f"  Source: {os.environ.get('GITHUB_SERVER_URL', 'local')}/{os.environ.get('GITHUB_REPOSITORY', 'repo')}")

    # In production, this would be:
    #   POST /api/deployments/{deployment_id}/create_flow_run
    #   with body: {"name": run_name, "parameters": {"folder": folder}}

    return run_name


def main():
    parser = argparse.ArgumentParser(description="Submit model training job to Prefect")
    parser.add_argument("--job-path", required=True, help="Path to the job folder")
    parser.add_argument("--deployment-id", default=os.environ.get("PREFECT_DEPLOYMENT_ID", "model-runner"))
    parser.add_argument("--source-repo", default=os.environ.get("GITHUB_REPOSITORY", "unknown"))
    parser.add_argument("--commit", default=os.environ.get("GITHUB_SHA", "unknown"))
    args = parser.parse_args()

    cfg = load_model_config(args.job_path)
    model_name = cfg.get("model_name", Path(args.job_path).name)
    folder = f"jobs/{Path(args.job_path).name}"

    run_name = submit_flow_run(args.deployment_id, folder, model_name)

    print(f"\nSubmitted: {model_name} -> {run_name}")

    # Write the flow run info to a file for the monitoring step
    output = {
        "job_path": args.job_path,
        "model_name": model_name,
        "run_name": run_name,
        "deployment_id": args.deployment_id,
        "folder": folder,
    }
    with open(f"flow-run-{model_name}.json", "w") as f:
        json.dump(output, f, indent=2)


if __name__ == "__main__":
    main()
