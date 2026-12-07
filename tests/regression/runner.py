#!/usr/bin/env python3
"""
Q250-V3-Opti CUDA/TensorRT Regression Test Runner.

CLI tool for running the regression suite and generating JSON reports.
Can be used in CI pipelines to detect performance regressions.

Usage:
    python tests/regression/runner.py [--output report.json] [--threshold 0.20]

Exit codes:
    0 — All regression checks passed
    1 — Regression detected or test failure
    2 — Error
"""

import argparse
import json
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description="Run Q250-V3-Opti CUDA/TensorRT regression suite")
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Write JSON report to this file",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=0.20,
        help="Regression threshold as fraction of baseline (default: 0.20 = 20%%)",
    )
    parser.add_argument(
        "--store-baselines",
        action="store_true",
        help="Store measured values as new baselines (Q250_STORE_BASELINES=1)",
    )
    parser.add_argument(
        "--pytest-args",
        type=str,
        default="",
        help="Additional pytest arguments",
    )
    args = parser.parse_args()

    regression_dir = Path(__file__).resolve().parent

    # Build pytest command
    pytest_cmd = [
        sys.executable,
        "-m",
        "pytest",
        str(regression_dir),
        "-v",
        "--tb=short",
    ]

    if args.store_baselines:
        import os

        os.environ["Q250_STORE_BASELINES"] = "1"

    if args.pytest_args:
        pytest_cmd.extend(args.pytest_args.split())

    print("=" * 60)
    print("Q250-V3-Opti CUDA/TensorRT Regression Suite")
    print("=" * 60)
    print(f"Regression dir: {regression_dir}")
    print(f"Threshold: {args.threshold:.0%}")
    print(f"Command: {' '.join(pytest_cmd)}")
    print("=" * 60)

    # Run pytest
    result = subprocess.run(pytest_cmd, capture_output=True, text=True)

    # Print output
    print(result.stdout)
    if result.stderr:
        print("STDERR:", result.stderr)

    # Build report
    report = {
        "exit_code": result.returncode,
        "passed": result.returncode == 0,
        "threshold": args.threshold,
        "regression_dir": str(regression_dir),
        "stdout": result.stdout,
        "stderr": result.stderr,
    }

    # Try to parse pytest summary line
    for line in result.stdout.splitlines():
        if "passed" in line and ("failed" in line or "error" in line or "skipped" in line):
            report["summary_line"] = line.strip()
            break
        elif "passed" in line and "==" in line:
            report["summary_line"] = line.strip()
            break

    # Write report
    if args.output:
        output_path = Path(args.output)
        output_path.write_text(json.dumps(report, indent=2))
        print(f"\nReport written to: {output_path}")

    print("=" * 60)
    if result.returncode == 0:
        print("REGRESSION SUITE: ALL CHECKS PASSED")
    else:
        print("REGRESSION SUITE: FAILURES DETECTED")
    print("=" * 60)

    sys.exit(result.returncode)


if __name__ == "__main__":
    main()
