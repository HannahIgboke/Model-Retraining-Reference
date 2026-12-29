"""
CI-03: Configuration Validation

Validates that model-config.yml is well-formed, has all required keys,
and does not contain platform values that should come from environment variables.
"""

import os
import re
from pathlib import Path

import yaml

from config import REQUIRED_CONFIG_KEYS, BANNED_CONFIG_KEY_FRAGMENTS, TEAMS_FILE_URL, NOT_ALLOWED_AS_TEAM


def run(job_path: Path, result):
    """Run CI-03 checks."""
    print("CI-03: Configuration Validation")
    print("-" * 40)

    config_path = job_path / "model-config.yml"
    if not config_path.is_file():
        result.fail("CI-03", "model-config.yml not found.")
        return

    # Parse the YAML
    try:
        cfg = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        result.fail("CI-03", f"model-config.yml is not valid YAML: {e}")
        return

    if not isinstance(cfg, dict):
        result.fail("CI-03", "model-config.yml did not parse to a mapping.")
        return

    # Check required top-level keys
    for key in REQUIRED_CONFIG_KEYS:
        if key not in cfg:
            result.fail("CI-03", f"Missing required key: '{key}' at the top level.")
            return

    result.pass_("CI-03", "All required top-level keys present.")

    # Check team is valid
    team = cfg.get("team", "")
    if not team:
        result.fail("CI-03", "Team is empty or missing.")
    elif team in NOT_ALLOWED_AS_TEAM:
        result.fail("CI-03", f"'{team}' is not a valid model-owning team.")
    else:
        result.pass_("CI-03", f"Team: {team}")

    # Check no banned config keys
    def _check_keys(data, path=""):
        if isinstance(data, dict):
            for k, v in data.items():
                full_key = f"{path}.{k}" if path else k
                for banned in BANNED_CONFIG_KEY_FRAGMENTS:
                    if banned in k.lower():
                        result.fail(
                            "CI-03",
                            f"Banned key '{full_key}' found in model-config.yml. "
                            f"Platform/credential values must come from environment variables.",
                        )
                _check_keys(v, full_key)
        elif isinstance(data, list):
            for i, v in enumerate(data):
                _check_keys(v, f"{path}[{i}]")

    _check_keys(cfg)

    # Check value sanity
    # model section must have algorithm
    model = cfg.get("model", {})
    if not model.get("primary", {}).get("algorithm"):
        result.fail("CI-03", "model.primary.algorithm is required.")

    # retraining schedule must be valid cron
    retraining = cfg.get("retraining", {})
    if retraining.get("enabled"):
        schedule = retraining.get("schedule", "")
        if not schedule:
            result.fail("CI-03", "retraining.schedule is required when retraining is enabled.")
        else:
            # Basic cron validation: 5 fields
            parts = schedule.strip().split()
            if len(parts) != 5:
                result.fail("CI-03", f"Invalid cron schedule '{schedule}'. Must have exactly 5 fields.")
            else:
                result.pass_("CI-03", f"Cron schedule: {schedule}")

    print()
