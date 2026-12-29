#!/usr/bin/env python3
"""
validate-data-source.py

CI gate: verify that the data source referenced in a job's model-config.yml
is well-formed. For the dataset store pattern, this checks that the prefix
is a valid relative key with no scheme or absolute path.

Called during PR checks, before the full CI suite runs.
"""

import argparse
import os
import sys

import yaml


def validate_dataset_store(config_path: str) -> int:
    """Validate the dataset store configuration."""
    if not os.path.isfile(config_path):
        print(f"FAIL: model-config.yml not found at '{config_path}'", file=sys.stderr)
        return 1

    with open(config_path, "r") as f:
        try:
            cfg = yaml.safe_load(f)
        except yaml.YAMLError as e:
            print(f"FAIL: Failed to parse model-config.yml: {e}", file=sys.stderr)
            return 1

    data = cfg.get("data", {})
    prefix = data.get("dataset_prefix", "")

    if not prefix:
        print("FAIL: data.dataset_prefix is missing or empty.", file=sys.stderr)
        return 1

    # Check it's a valid relative path
    if "://" in prefix.lower():
        print(f"FAIL: dataset_prefix must be a relative key, not a URL (got '{prefix}')", file=sys.stderr)
        return 1

    if prefix.startswith("/"):
        print(f"FAIL: dataset_prefix must not start with '/' (got '{prefix}')", file=sys.stderr)
        return 1

    print(f"PASS: dataset_prefix '{prefix}' is well-formed.")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Validate data source configuration")
    parser.add_argument("--model-config", default="model-config.yml")
    args = parser.parse_args()
    return validate_dataset_store(args.model_config)


if __name__ == "__main__":
    sys.exit(main())
