"""
CI-04: Secrets & Security

Scans .py files for hardcoded credentials. Any match is a hard FAIL.
"""

import re
from pathlib import Path

from config import SECRET_PATTERNS


def run(job_path: Path, result):
    """Run CI-04 checks."""
    print("CI-04: Secrets & Security")
    print("-" * 40)

    found_any = False
    for py_file in job_path.rglob("*.py"):
        if py_file.name.startswith("test_"):
            continue

        content = py_file.read_text(encoding="utf-8", errors="replace")
        rel_path = py_file.relative_to(job_path)

        for pattern_name, pattern in SECRET_PATTERNS.items():
            matches = re.findall(pattern, content)
            if matches:
                result.fail(
                    "CI-04",
                    f"Potential {pattern_name} found in {rel_path}. "
                    f"Credentials must be injected via environment variables, not hardcoded.",
                )
                found_any = True

    if not found_any:
        result.pass_("CI-04", "No hardcoded secrets detected.")

    print()
