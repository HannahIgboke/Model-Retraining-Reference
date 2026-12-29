"""
CI-06: Serving Contract

Validates that the serving configuration is complete and consistent.
Checks for issues like label leakage (target column appearing in inputs).
"""

from pathlib import Path
import yaml


def run(job_path: Path, result):
    """Run CI-06 checks."""
    print("CI-06: Serving Contract")
    print("-" * 40)

    config_path = job_path / "model-config.yml"
    if not config_path.is_file():
        result.fail("CI-06", "model-config.yml not found.")
        return

    cfg = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    serving = cfg.get("serving", {})
    data = cfg.get("data", {})

    # Check route_slug
    route_slug = serving.get("route_slug", "")
    if not route_slug:
        result.fail("CI-06", "serving.route_slug is required.")
    elif not route_slug.islower() or not route_slug.replace("-", "").isalnum():
        result.fail("CI-06", f"serving.route_slug must be lowercase and use hyphens, got '{route_slug}'.")
    else:
        result.pass_("CI-06", f"Route slug: {route_slug}")

    # Check input_columns
    input_cols = serving.get("input_columns", [])
    if not input_cols:
        result.warn("CI-06", "serving.input_columns is empty. Predict will use positional columns.")
    elif not isinstance(input_cols, list):
        result.fail("CI-06", "serving.input_columns must be a list of strings.")
    else:
        result.pass_("CI-06", f"{len(input_cols)} input columns declared.")

    # Check for label leakage
    target_column = data.get("label_column", "")
    if target_column and target_column in input_cols:
        result.fail(
            "CI-06",
            f"Label leakage detected: target column '{target_column}' "
            f"is also in serving.input_columns.",
        )
    else:
        result.pass_("CI-06", "No label leakage detected.")

    # Check smoke_request
    smoke = serving.get("smoke_request", {})
    instances = smoke.get("instances", [])
    if not instances:
        result.warn("CI-06", "serving.smoke_request.instances is empty. Required for onboarding.")
    else:
        result.pass_("CI-06", f"{len(instances)} smoke test instances provided.")

    # Check candidate_alias
    candidate_alias = serving.get("candidate_alias", "")
    if not candidate_alias:
        result.warn("CI-06", "serving.candidate_alias not set. Defaulting to 'candidate'.")

    print()
