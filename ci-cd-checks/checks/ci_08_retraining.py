"""
CI-08: Retraining Readiness

This is the most important CI check for our retraining pipeline. It verifies
that a job folder that claims to support retraining actually has all the
necessary code in place.

A folder opts in by setting retraining.enabled: true in model-config.yml.
This is a CLAIM. CI-08 provides the PROOF.

Checks performed:
1. mode-dispatch       - main.py has a 'retrain' mode branch
2. implementation-present - a retrain/ package or retrain.py exists
3. package-marker      - retrain/ has __init__.py (if it's a package)
4. implementation-parses - all retrain files parse cleanly
5. implementation-wired - some job module imports the retrain code
6. data-fetch          - the retrain code reads from a real data source
7. no-hardcoded-secrets - no credentials in retrain code
8. schedule-format     - the declared cron schedule is valid
"""

import ast
import re
from pathlib import Path

import yaml

from config import SECRET_PATTERNS


def run(job_path: Path, result):
    """Run CI-08 checks. Only runs for folders that opt into retraining."""
    print("CI-08: Retraining Readiness")
    print("-" * 40)

    config_path = job_path / "model-config.yml"
    if not config_path.is_file():
        result.skip("CI-08", "No model-config.yml found.")
        return

    cfg = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    rt = cfg.get("retraining", {})

    if not rt.get("enabled"):
        result.pass_("CI-08", "Retraining not enabled. Skipping retrain checks.")
        return

    print("  Retraining is ENABLED. Running proof checks...")
    print()

    # ---------------------------------------------------------------
    # Check 1: mode-dispatch - main.py must have a retrain mode branch
    # ---------------------------------------------------------------
    main_py = job_path / "main.py"
    if not main_py.is_file():
        result.fail("CI-08:mode-dispatch", "main.py not found. Cannot verify retrain mode dispatch.")
        return

    main_source = main_py.read_text(encoding="utf-8")
    has_retrain_dispatch = (
        'mode == "retrain"' in main_source or
        "'retrain'" in main_source or
        '"retrain"' in main_source
    )

    if not has_retrain_dispatch:
        result.fail(
            "CI-08:mode-dispatch",
            "main.py does not dispatch on a 'retrain' mode. "
            "Expected: if mode == 'retrain': or similar.",
        )
    else:
        result.pass_("CI-08:mode-dispatch", "main.py dispatches on retrain mode.")

    # ---------------------------------------------------------------
    # Check 2: implementation-present - retrain/ or retrain.py exists
    # ---------------------------------------------------------------
    retrain_dir = job_path / "retrain"
    retrain_py = job_path / "retrain.py"

    if retrain_dir.is_dir():
        result.pass_("CI-08:implementation-present", "retrain/ package exists.")
        retrain_files = list(retrain_dir.rglob("*.py"))
        is_package = True
    elif retrain_py.is_file():
        result.pass_("CI-08:implementation-present", "retrain.py module exists.")
        retrain_files = [retrain_py]
        is_package = False
    else:
        result.fail(
            "CI-08:implementation-present",
            "No retrain/ package or retrain.py found. "
            "Create a retrain/ package with the required modules.",
        )
        return

    # ---------------------------------------------------------------
    # Check 3: package-marker - __init__.py must exist for packages
    # ---------------------------------------------------------------
    if is_package:
        init_file = retrain_dir / "__init__.py"
        if not init_file.is_file():
            result.fail("CI-08:package-marker", "retrain/ is missing __init__.py.")
        else:
            result.pass_("CI-08:package-marker", "retrain/ has __init__.py.")

    # ---------------------------------------------------------------
    # Check 4: implementation-parses - all files parse cleanly
    # ---------------------------------------------------------------
    parse_errors = 0
    for py_file in retrain_files:
        try:
            ast.parse(py_file.read_text(encoding="utf-8"))
        except SyntaxError as e:
            result.fail("CI-08:implementation-parses", f"{py_file.name} has syntax errors: {e}")
            parse_errors += 1

    if parse_errors == 0:
        result.pass_("CI-08:implementation-parses", "All retrain files parse cleanly.")

    # ---------------------------------------------------------------
    # Check 5: implementation-wired - a job module OUTSIDE the retrain
    # package must actually import the retrain code. We exclude the retrain
    # files themselves; otherwise the check would pass just because those
    # files contain the word "retrain", proving nothing about wiring.
    # ---------------------------------------------------------------
    retrain_paths = set(retrain_files)
    job_py_files = [f for f in job_path.rglob("*.py") if f not in retrain_paths]
    import_pattern = re.compile(r"(?:from|import)\s+retrain\b")
    imported = False
    for py_file in job_py_files:
        source = py_file.read_text(encoding="utf-8")
        if import_pattern.search(source) or "run_retrain" in source:
            imported = True
            break

    if imported:
        result.pass_("CI-08:implementation-wired", "main.py imports the retrain code.")
    else:
        result.fail(
            "CI-08:implementation-wired",
            "No job module imports the retrain code. The retrain implementation "
            "exists but is not wired into main.py.",
        )

    # ---------------------------------------------------------------
    # Check 6: data-fetch - retrain code references a data source
    # ---------------------------------------------------------------
    data_source_refs = ["dataset_store", "DatasetStore", "FraudDatasetStore",
                        "load_all", "list_files", "get_latest_timestamp"]
    has_data_ref = False
    for py_file in retrain_files:
        content = py_file.read_text(encoding="utf-8")
        for ref in data_source_refs:
            if ref in content:
                has_data_ref = True
                break

    if has_data_ref:
        result.pass_("CI-08:data-fetch", "Retrain code reads from a data source (DatasetStore).")
    else:
        result.fail(
            "CI-08:data-fetch",
            "Retrain code does not appear to load data from any source. "
            "Expected references to DatasetStore or dataset store operations.",
        )

    # ---------------------------------------------------------------
    # Check 7: no-hardcoded-secrets
    # ---------------------------------------------------------------
    found_secret = False
    for py_file in retrain_files:
        content = py_file.read_text(encoding="utf-8", errors="replace")
        for pattern_name, pattern in SECRET_PATTERNS.items():
            if re.search(pattern, content):
                result.fail(
                    "CI-08:no-hardcoded-secrets",
                    f"Potential {pattern_name} found in {py_file.name}. "
                    f"Use environment variables instead.",
                )
                found_secret = True

    if not found_secret:
        result.pass_("CI-08:no-hardcoded-secrets", "No hardcoded secrets in retrain code.")

    # ---------------------------------------------------------------
    # Check 8: schedule-format
    # ---------------------------------------------------------------
    schedule = rt.get("schedule", "")
    if not schedule:
        result.fail("CI-08:schedule-format", "retraining.schedule is required when retraining is enabled.")
    else:
        parts = schedule.strip().split()
        if len(parts) != 5:
            result.fail(
                "CI-08:schedule-format",
                f"Invalid cron expression '{schedule}'. Must have exactly 5 fields "
                f"(minute hour day month weekday).",
            )
        else:
            # Check each field is a valid cron value
            valid = True
            for i, part in enumerate(parts):
                if part == "*" or part == "?":
                    continue
                if part.isdigit():
                    val = int(part)
                    if i == 0 and not (0 <= val <= 59):
                        valid = False
                    elif i == 1 and not (0 <= val <= 23):
                        valid = False
                    elif i == 2 and not (1 <= val <= 31):
                        valid = False
                    elif i == 3 and not (1 <= val <= 12):
                        valid = False
                    elif i == 4 and not (0 <= val <= 7):
                        valid = False
                elif not any(c.isdigit() for c in part):
                    valid = False

            if valid:
                result.pass_("CI-08:schedule-format", f"Valid cron schedule: '{schedule}'")
            else:
                result.fail("CI-08:schedule-format", f"Invalid cron value in '{schedule}'.")

    print("  CI-08 checks complete.")
    print()
