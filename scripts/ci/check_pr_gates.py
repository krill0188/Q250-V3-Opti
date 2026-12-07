#!/usr/bin/env python3
# =============================================================================
# Q250-V3-Opti: PR Validation Gate Checker
# Validates that mandatory PR-blocking gates (1, 2, 3, 5) have passed
# by checking the CI workflow run status.
# =============================================================================
# Usage: python3 scripts/ci/check_pr_gates.py [--pr-number N] [--repo OWNER/REPO]
# Exit codes: 0 = all mandatory gates PASS, 1 = any mandatory gate FAIL
# =============================================================================

import argparse
import json
import os
import sys
import subprocess
from pathlib import Path

# Mandatory PR-blocking gates (must PASS for PR merge)
MANDATORY_GATES = [
    "Gate 1: Lint & Format Check",
    "Gate 2: Unit Tests (CPU) (3.10)",
    "Gate 2: Unit Tests (CPU) (3.11)",
    "Gate 3: MAVLink Generation Test",
    "Gate 5: Docker Compose Validate",
]

# Conditional gates (require AWS g5.xlarge runner)
CONDITIONAL_GATES = [
    "Gate 4: Build Docker Image",
    "Gate 6: CUDA Build & Kernel Tests (sm_86)",
    "Gate 7: TensorRT FP16 Export & Validation",
    "Gate 8: TensorRT INT8 Calibration Comparison",
]


def get_workflow_runs(pr_number: int, repo: str) -> list:
    """Fetch workflow runs for a PR using gh CLI."""
    try:
        result = subprocess.run(
            [
                "gh", "api",
                f"/repos/{repo}/actions/runs",
                "--jq", f".workflow_runs[] | select(.pull_requests[].number == {pr_number}) | {{name, conclusion, head_sha, html_url, jobs_url}}",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            print(f"[WARN] gh API failed: {result.stderr}", file=sys.stderr)
            return []
        runs = []
        for line in result.stdout.strip().split("\n"):
            if line:
                runs.append(json.loads(line))
        return runs
    except Exception as e:
        print(f"[ERROR] Failed to fetch workflow runs: {e}", file=sys.stderr)
        return []


def get_job_statuses(jobs_url: str) -> dict:
    """Fetch job statuses for a workflow run."""
    try:
        result = subprocess.run(
            ["gh", "api", jobs_url, "--jq", ".jobs[] | {name, conclusion}"],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            return {}
        jobs = {}
        for line in result.stdout.strip().split("\n"):
            if line:
                job = json.loads(line)
                jobs[job["name"]] = job["conclusion"]
        return jobs
    except Exception as e:
        print(f"[ERROR] Failed to fetch job statuses: {e}", file=sys.stderr)
        return {}


def check_pr_gates(pr_number: int, repo: str) -> int:
    """Check if all mandatory gates passed for a PR."""
    print(f"[INFO] Checking PR #{pr_number} in {repo}")
    print(f"[INFO] Mandatory gates: {', '.join(MANDATORY_GATES)}")

    runs = get_workflow_runs(pr_number, repo)
    if not runs:
        print("[ERROR] No workflow runs found for this PR")
        return 1

    # Find the latest CI workflow run
    ci_runs = [r for r in runs if "CI" in r["name"] or "Quality" in r["name"]]
    if not ci_runs:
        print("[ERROR] No CI/Quality workflow runs found")
        return 1

    latest_run = max(ci_runs, key=lambda r: r.get("head_sha", ""))
    print(f"[INFO] Checking run: {latest_run['name']} ({latest_run['html_url']})")
    print(f"[INFO] Overall conclusion: {latest_run.get('conclusion', 'unknown')}")

    jobs = get_job_statuses(latest_run["jobs_url"])
    if not jobs:
        print("[ERROR] No job statuses found")
        return 1

    print("\n=== Job Statuses ===")
    all_pass = True

    # Check mandatory gates
    for gate in MANDATORY_GATES:
        status = jobs.get(gate, "missing")
        if status == "success":
            print(f"  ✅ {gate}: PASS")
        elif status in ("failure", "cancelled", "timed_out"):
            print(f"  ❌ {gate}: {status.upper()} — BLOCKS PR MERGE")
            all_pass = False
        else:
            print(f"  ⏳ {gate}: {status} — NOT YET COMPLETED")
            all_pass = False

    # Report conditional gates
    print("\n=== Conditional Gates (require AWS g5.xlarge) ===")
    for gate in CONDITIONAL_GATES:
        status = jobs.get(gate, "missing")
        if status == "success":
            print(f"  ✅ {gate}: PASS")
        elif status in ("failure", "cancelled", "timed_out"):
            print(f"  ❌ {gate}: {status.upper()}")
        elif status == "skipped":
            print(f"  ⏭️  {gate}: SKIPPED (runner not available)")
        else:
            print(f"  ⏳ {gate}: {status}")

    # Check summary job if exists
    summary_jobs = [k for k in jobs if "summary" in k.lower() or "Summary" in k]
    if summary_jobs:
        print(f"\n=== Summary Job ===")
        for job_name in summary_jobs:
            print(f"  {job_name}: {jobs[job_name]}")

    print()
    if all_pass:
        print("✅ ALL MANDATORY PR-BLOCKING GATES PASSED — PR ready for merge")
        return 0
    else:
        print("❌ SOME MANDATORY GATES FAILED OR PENDING — PR BLOCKED")
        return 1


def main():
    parser = argparse.ArgumentParser(description="Check PR mandatory gate status")
    parser.add_argument("--pr-number", type=int, help="PR number to check")
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""), help="Owner/repo (default: GITHUB_REPOSITORY)")
    args = parser.parse_args()

    if not args.pr_number:
        # Try to get from GH event
        event_path = os.environ.get("GITHUB_EVENT_PATH")
        if event_path and Path(event_path).exists():
            with open(event_path) as f:
                event = json.load(f)
                args.pr_number = event.get("pull_request", {}).get("number")
    
    if not args.pr_number:
        print("[ERROR] PR number required (--pr-number or GITHUB_EVENT_PATH)", file=sys.stderr)
        return 1
    
    if not args.repo:
        print("[ERROR] Repository required (--repo or GITHUB_REPOSITORY)", file=sys.stderr)
        return 1

    return check_pr_gates(args.pr_number, args.repo)


if __name__ == "__main__":
    sys.exit(main())