"""
CI Checks Main Orchestrator

Runs all 8 CI check categories in sequence against a job folder.
Each category appends results to a shared CheckResult object.
At the end, it prints the report and exits with 0 (pass) or 1 (fail).
"""

import argparse
import sys
from pathlib import Path

from result import CheckResult


def run_all_checks(job_path: Path) -> int:
    """Run all CI check categories against a job folder.

    Args:
        job_path: Path to the job folder (e.g., jobs/fraud_detection)

    Returns:
        Exit code: 0 if all checks pass, 1 if any fail.
    """
    result = CheckResult()

    if not job_path.is_dir():
        print(f"ERROR: Job path does not exist: {job_path}")
        return 1

    print()
    print("=" * 70)
    print(f"ML CI CHECKS - {job_path.name}")
    print("=" * 70)
    print()

    # Run each category in sequence
    checks = [
        ("CI-01", "Minimum Requirements"),
        ("CI-02", "Dependency Integrity"),
        ("CI-03", "Configuration Validation"),
        ("CI-04", "Secrets & Security"),
        ("CI-05", "Training Correctness"),
        ("CI-06", "Serving Contract"),
        ("CI-07", "Execution Alignment"),
        ("CI-08", "Retraining Readiness"),
    ]

    for module_name, check_name in checks:
        try:
            module = __import__(f"ci_{module_name.lower().replace('-', '_')}", fromlist=["run"])
            module.run(job_path, result)
        except Exception as e:
            print(f"  ERROR running {module_name}: {e}")
            import traceback
            traceback.print_exc()
            result.fail(module_name, f"Check execution error: {e}")

    return result.report()


def parse_args():
    parser = argparse.ArgumentParser(description="Run ML CI checks for a job folder.")
    parser.add_argument("--job-path", required=True, help="Path to the job folder to check")
    parser.add_argument("--repo-root", default=".", help="Repository root path")
    return parser.parse_args()


def main():
    args = parse_args()
    job_path = Path(args.job_path).resolve()
    exit_code = run_all_checks(job_path)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
