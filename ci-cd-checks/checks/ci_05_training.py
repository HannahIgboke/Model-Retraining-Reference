"""
CI-05: Training Correctness

Uses AST parsing to verify that the training code actually logs to MLflow.
This prevents the case where code imports and runs cleanly but produces
a useless run with no logged model.
"""

import ast
from pathlib import Path

import yaml


def run(job_path: Path, result):
    """Run CI-05 checks."""
    print("CI-05: Training Correctness")
    print("-" * 40)

    config_path = job_path / "model-config.yml"
    if not config_path.is_file():
        result.fail("CI-05", "model-config.yml not found. Cannot verify training contract.")
        return

    cfg = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}

    # Check training.py exists
    training_path = job_path / "training.py"
    if not training_path.is_file():
        result.fail("CI-05", "training.py not found.")
        return

    try:
        tree = ast.parse(training_path.read_text(encoding="utf-8"))
    except SyntaxError as e:
        result.fail("CI-05", f"training.py has syntax errors: {e}")
        return

    source = training_path.read_text(encoding="utf-8")

    # Check: has train() function
    has_train_func = any(
        isinstance(node, ast.FunctionDef) and node.name == "train"
        for node in ast.walk(tree)
    )
    if not has_train_func:
        result.fail("CI-05", "training.py must have a top-level train() function.")
    else:
        result.pass_("CI-05", "train() function found in training.py.")

    # Check: uses mlflow.start_run
    if "mlflow.start_run" not in source:
        result.fail("CI-05", "training.py must call mlflow.start_run.")
    else:
        result.pass_("CI-05", "mlflow.start_run found.")

    # Check: logs metrics
    if "mlflow.log_metric" not in source and "mlflow.log_metrics" not in source:
        result.fail("CI-05", "training.py must log metrics (log_metric/log_metrics).")
    else:
        result.pass_("CI-05", "MLflow metric logging found.")

    # Check: registers model
    if "registered_model_name" not in source and "log_model" not in source:
        result.fail("CI-05", "training.py must register a model (log_model with registered_model_name).")
    else:
        result.pass_("CI-05", "Model registration found.")

    # Check: sets alias or tag
    candidate_alias = cfg.get("serving", {}).get("candidate_alias", "candidate")
    if candidate_alias in source or "set_registered_model_alias" in source:
        result.pass_("CI-05", f"Alias '{candidate_alias}' is being set.")
    else:
        result.warn("CI-05", f"Alias '{candidate_alias}' not found in training.py. "
                    "This is needed for the candidate/champion workflow.")

    # Check: sets team tag
    team = cfg.get("team", "")
    if team:
        if "set_experiment_tag" in source or "set_experiment_tags" in source:
            result.pass_("CI-05", "Experiment team tag set.")
        else:
            result.fail("CI-05", "training.py must set the team tag on the experiment "
                        "(set_experiment_tag('team', ...)).")
        if "set_registered_model_tag" in source:
            result.pass_("CI-05", "Registered model team tag set.")
        else:
            result.fail("CI-05", "training.py must set the team tag on the registered model "
                        "(set_registered_model_tag(...)).")

    print()
