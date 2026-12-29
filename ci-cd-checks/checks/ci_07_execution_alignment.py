"""
CI-07: Job Execution Alignment

Confirms the job folder's actual location matches what the Prefect runner
will assume at runtime. The runner expects a specific path structure
(e.g., jobs/<model_name>), so this check catches structural issues
before they cause runtime failures.
"""

from pathlib import Path


def run(job_path: Path, result):
    """Run CI-07 checks."""
    print("CI-07: Job Execution Alignment")
    print("-" * 40)

    # Check that the job folder lives at jobs/<name> relative to the repo root
    # We look at the path structure: .../jobs/<model_name>
    parts = job_path.parts

    # Find 'jobs' in the path
    if "jobs" in parts:
        jobs_idx = parts.index("jobs")
        if jobs_idx + 1 < len(parts):
            job_name = parts[jobs_idx + 1]
            expected = f"jobs/{job_name}"
            result.pass_("CI-07", f"Job folder structure: {expected}")
        else:
            result.fail("CI-07", "Job path ends at 'jobs/' without a model folder name.")
            return
    else:
        # Check if the folder name itself could be the model name
        result.warn(
            "CI-07",
            f"Job path does not contain a 'jobs/' parent folder. "
            f"Expected structure: jobs/<model_name>/",
        )

    print()
