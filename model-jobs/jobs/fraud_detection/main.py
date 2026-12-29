"""
Main entry point for the BekeKudiPay fraud detection model.

This is called by the Prefect runner when a flow run executes.
The JOB_MODE environment variable determines which mode to run:

Modes:
    train     (default)  - Train a new model and register as candidate
    predict              - Run prediction on input data
    retrain              - Weekly retrain: check for new data, train if available,
                           register candidate, notify owner
"""

import os
import sys
import json

# Ensure we can import from this directory
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from training import train
from predict import predict as run_predict


def main(mode: str = "train") -> dict:
    mode = (mode or "").strip().lower()

    if mode == "predict":
        print("[MODE] predict")
        return run_predict([])

    if mode == "retrain":
        print("[MODE] retrain")
        from retrain.run import run_retrain
        return run_retrain()

    if mode == "train":
        print("[MODE] train")
        return train()

    print(f"[WARNING] Unknown mode: '{mode}'. Defaulting to train.")
    return train()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="BekeKudiPay Fraud Detection")
    parser.add_argument(
        "--mode",
        default=os.environ.get("JOB_MODE", "train"),
        choices=["train", "predict", "retrain"],
        help="Execution mode (default: train, or JOB_MODE env var)",
    )
    args = parser.parse_args()

    result = main(args.mode)
    print(json.dumps(result, indent=2, default=str))
