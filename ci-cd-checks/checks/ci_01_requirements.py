"""
CI-01: Minimum Requirements

Validates that the job folder contains all required files and does not
have structural issues like upward relative imports.
"""

import ast
import os
from pathlib import Path

from config import REQUIRED_FILES, MAX_FILE_SIZE_MB, SIZE_CHECK_SKIP_EXTENSIONS, DATA_FILE_EXTENSIONS


def run(job_path: Path, result):
    """Run CI-01 checks."""
    print("CI-01: Minimum Requirements")
    print("-" * 40)

    # Check required files exist
    all_found = True
    for fname in REQUIRED_FILES:
        fpath = job_path / fname
        if fpath.is_file():
            result.pass_("CI-01", f"Required file present: {fname}")
        else:
            result.fail("CI-01", f"Missing required file: {fname}")
            all_found = False

    if not all_found:
        return

    # Check for upward relative imports
    for py_file in job_path.rglob("*.py"):
        if py_file.name.startswith("test_"):
            continue
        try:
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.level and node.level > 1:
                    result.fail(
                        "CI-01",
                        f"Upward relative import in {py_file.name}: "
                        f"from {'..' * node.level} import ...",
                    )
        except SyntaxError:
            result.warn("CI-01", f"Could not parse {py_file.name} to check imports.")

    # Check for large files
    for fpath in job_path.rglob("*"):
        if fpath.is_file():
            ext = fpath.suffix.lower()
            if ext in SIZE_CHECK_SKIP_EXTENSIONS:
                continue
            size_mb = fpath.stat().st_size / (1024 * 1024)
            if size_mb > MAX_FILE_SIZE_MB:
                if ext in DATA_FILE_EXTENSIONS:
                    result.warn(
                        "CI-01",
                        f"Large data file {fpath.name} ({size_mb:.1f} MB). "
                        f"Datasets should live in the S3 dataset store, not in git.",
                    )
                else:
                    result.warn(
                        "CI-01",
                        f"Large file {fpath.name} ({size_mb:.1f} MB).",
                    )

    print()
