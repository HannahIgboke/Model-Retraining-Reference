"""
Check result accumulator.

Each CI check module appends its results to a shared CheckResult object.
At the end, result.report() prints every PASS/WARN/FAIL line and returns
exit code 1 if any category recorded a failure.

WARN never blocks the merge. Only FAIL does.
"""

from __future__ import annotations

from typing import Optional


class CheckResult:
    """Accumulates PASS, WARN, and FAIL results from all check categories."""

    def __init__(self):
        self.results: list[dict] = []

    def pass_(self, check: str, message: str = ""):
        self.results.append({"status": "PASS", "check": check, "message": message})

    def warn(self, check: str, message: str):
        self.results.append({"status": "WARN", "check": check, "message": message})

    def fail(self, check: str, message: str):
        self.results.append({"status": "FAIL", "check": check, "message": message})

    def has_failures(self) -> bool:
        return any(r["status"] == "FAIL" for r in self.results)

    def report(self) -> int:
        """Print results and return exit code (0 = pass, 1 = fail)."""
        print()
        print("=" * 70)
        print("CI CHECK RESULTS")
        print("=" * 70)
        print()

        passed = 0
        warned = 0
        failed = 0

        for r in self.results:
            status = r["status"]
            check = r["check"]
            message = r["message"]

            if status == "PASS":
                print(f"  [PASS] {check}")
                passed += 1
            elif status == "WARN":
                print(f"  [WARN] {check}: {message}")
                warned += 1
            elif status == "FAIL":
                print(f"  [FAIL] {check}: {message}")
                failed += 1

        print()
        print("-" * 70)
        print(f"  {passed} passed, {warned} warnings, {failed} failures")
        print("-" * 70)
        print()

        if failed > 0:
            print("  Some checks FAILED. Fix the issues above and re-run.")
            return 1
        else:
            print("  All checks passed!")
            return 0
