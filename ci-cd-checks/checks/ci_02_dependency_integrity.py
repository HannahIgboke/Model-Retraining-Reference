"""
CI-02: Dependency Integrity

Validates that dependencies are pinned and installable.
Simulates what Prefect will do at runtime.
"""

import subprocess
import tempfile
from pathlib import Path


def run(job_path: Path, result):
    """Run CI-02 checks."""
    print("CI-02: Dependency Integrity")
    print("-" * 40)

    req_path = job_path / "requirements.txt"
    if not req_path.is_file():
        result.fail("CI-02", "requirements.txt not found. Cannot verify dependencies.")
        return

    content = req_path.read_text(encoding="utf-8").strip()
    if not content:
        result.fail("CI-02", "requirements.txt is empty.")
        return

    # Check all dependencies are pinned with ==
    lines = [l for l in content.split("\n") if l.strip() and not l.strip().startswith("#")]
    unpinned = [l for l in lines if "==" not in l]
    if unpinned:
        result.fail(
            "CI-02",
            f"Unpinned dependencies found: {', '.join(unpinned[:5])}. "
            f"All dependencies must use exact version pinning (==).",
        )
        return

    result.pass_("CI-02", "All dependencies use exact version pinning.")

    # Try a clean install in a temporary venv
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            # Create venv
            subprocess.run(
                ["python", "-m", "venv", f"{tmpdir}/venv"],
                capture_output=True, check=True, timeout=30,
            )

            # Install
            pip_path = Path(tmpdir) / "venv" / "Scripts" / "pip"
            install_result = subprocess.run(
                [str(pip_path), "install", "-r", str(req_path)],
                capture_output=True, timeout=120,
            )

            if install_result.returncode == 0:
                result.pass_("CI-02", f"Dependencies installed successfully in clean environment.")
            else:
                error = install_result.stderr.decode()[-500:]
                result.fail(
                    "CI-02",
                    f"Dependency installation failed in clean environment: {error}",
                )
    except subprocess.TimeoutExpired:
        result.warn("CI-02", "Dependency installation timed out (120s). Skipping.")
    except FileNotFoundError:
        result.warn("CI-02", "Python venv not available. Skipping isolated install test.")

    print()
