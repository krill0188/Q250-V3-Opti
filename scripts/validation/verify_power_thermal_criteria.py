#!/usr/bin/env python3
# =============================================================================
# Q250-V3-Opti: Power/Thermal Validation Acceptance Criteria Verification
# =============================================================================
# Verifies the acceptance criteria for multi-mode power/thermal profiling:
# 1. Zero thermal throttle events at nominal mode (MAXN) below 85°C
# 2. Power draw within spec for each nvpmodel mode (MAXN, 15W, 30W)
# 3. Frequency stability ±5% across all modes
# 4. Power/perf curves documented per mode
#
# Run ON the Jetson Orin device after multi-mode profiling completes.
#
# Exit codes:
#   0 - All acceptance criteria PASSED
#   1 - One or more criteria FAILED
#   2 - Missing profiling data
# =============================================================================

import argparse
import json
import sys
from pathlib import Path

RED = '\033[0;31m'
GREEN = '\033[0;32m'
YELLOW = '\033[1;33m'
BLUE = '\033[0;34m'
CYAN = '\033[0;36m'
NC = '\033[0m'

def log_info(msg): print(f"{BLUE}[INFO]{NC} {msg}")
def log_ok(msg): print(f"{GREEN}[OK]{NC}   {msg}")
def log_warn(msg): print(f"{YELLOW}[WARN]{NC} {msg}")
def log_err(msg): print(f"{RED}[ERR]{NC}  {msg}")
def log_mode(msg): print(f"{CYAN}[MODE]{NC} {msg}")

# Thresholds
TEMP_THRESHOLD_C = 85.0
FREQ_STABILITY_PCT = 5.0
POWER_THRESHOLDS = {
    "MAXN": 60.0,
    "15W": 16.5,
    "30W": 33.0,
}

def load_summary(profiling_dir: Path) -> dict:
    """Load multi-mode profiling summary."""
    summary_path = profiling_dir / "multimode_profiling_summary.json"
    if not summary_path.exists():
        # Try to find it in mode subdirectories
        for mode_dir in profiling_dir.glob("mode_*"):
            summary_path = mode_dir / "profiling_summary.json"
            if summary_path.exists():
                break
        else:
            return {}
    try:
        with open(summary_path, 'r') as f:
            return json.load(f)
    except Exception as e:
        log_err(f"Failed to load summary: {e}")
        return {}

def check_throttle_events(summary: dict) -> tuple[bool, str]:
    """Check 1: Zero thermal throttle events at nominal mode (MAXN) below 85°C."""
    log_info("Check 1: Zero thermal throttle events at nominal mode...")

    maxn_validation = summary.get('validation', {}).get('MAXN', {})
    if not maxn_validation:
        return False, "No MAXN mode validation data found"

    throttle_ok = maxn_validation.get('throttle_ok', False)
    throttle_details = [d for d in maxn_validation.get('details', []) if 'throttle' in d.lower()]

    if throttle_ok:
        log_ok("  MAXN mode: Zero thermal throttle events")
        return True, "MAXN mode: Zero thermal throttle events"
    else:
        log_err(f"  MAXN mode: Throttle events detected - {throttle_details}")
        return False, f"MAXN mode: {throttle_details}"

def check_thermal_thresholds(summary: dict) -> tuple[bool, str]:
    """Check 2: No thermal throttle below 85°C skin temp across all modes."""
    log_info("Check 2: Thermal thresholds (no throttle below 85°C)...")

    all_pass = True
    details = []

    for mode in ["MAXN", "15W", "30W"]:
        thermal_stats = summary.get('modes', {}).get(mode, {}).get('thermal', {})
        peak_temp = thermal_stats.get('overall_peak_C', 0)

        if peak_temp >= TEMP_THRESHOLD_C:
            all_pass = False
            details.append(f"{mode}: Peak {peak_temp:.1f}°C >= {TEMP_THRESHOLD_C}°C")
            log_err(f"  {mode}: Peak temperature {peak_temp:.1f}°C EXCEEDS {TEMP_THRESHOLD_C}°C threshold")
        else:
            details.append(f"{mode}: Peak {peak_temp:.1f}°C < {TEMP_THRESHOLD_C}°C")
            log_ok(f"  {mode}: Peak temperature {peak_temp:.1f}°C OK")

    if all_pass:
        return True, f"All modes below {TEMP_THRESHOLD_C}°C: {details}"
    else:
        return False, f"Thermal threshold violations: {details}"

def check_power_budget(summary: dict) -> tuple[bool, str]:
    """Check 3: Power draw within spec for each nvpmodel mode."""
    log_info("Check 3: Power budget compliance per mode...")

    all_pass = True
    details = []

    for mode in ["MAXN", "15W", "30W"]:
        power_stats = summary.get('modes', {}).get(mode, {}).get('power', {})
        avg_power = power_stats.get('avg_power_W', 0)
        threshold = POWER_THRESHOLDS.get(mode, 50.0)

        if avg_power >= threshold:
            all_pass = False
            details.append(f"{mode}: {avg_power:.1f}W >= {threshold}W")
            log_err(f"  {mode}: Average power {avg_power:.1f}W EXCEEDS {threshold}W budget")
        else:
            details.append(f"{mode}: {avg_power:.1f}W < {threshold}W")
            log_ok(f"  {mode}: Average power {avg_power:.1f}W within {threshold}W budget")

    if all_pass:
        return True, f"All modes within power budget: {details}"
    else:
        return False, f"Power budget violations: {details}"

def check_frequency_stability(summary: dict) -> tuple[bool, str]:
    """Check 4: Frequency stability ±5% across all modes."""
    log_info("Check 4: Frequency stability (±5%)...")

    all_pass = True
    details = []

    for mode in ["MAXN", "15W", "30W"]:
        freq_stats = summary.get('modes', {}).get(mode, {}).get('frequency', {})
        mode_pass = True

        for freq_name, freq_data in freq_stats.items():
            stability = freq_data.get('stability_pct', 0)
            if stability > FREQ_STABILITY_PCT:
                all_pass = False
                mode_pass = False
                details.append(f"{mode} {freq_name}: {stability:.1f}% > {FREQ_STABILITY_PCT}%")
                log_err(f"  {mode} {freq_name}: Stability {stability:.1f}% EXCEEDS {FREQ_STABILITY_PCT}%")
            else:
                details.append(f"{mode} {freq_name}: {stability:.1f}% ≤ {FREQ_STABILITY_PCT}%")
                log_ok(f"  {mode} {freq_name}: Stability {stability:.1f}% OK")

        if mode_pass:
            log_ok(f"  {mode}: All frequencies stable")

    if all_pass:
        return True, f"All modes frequency stable: {details}"
    else:
        return False, f"Frequency stability violations: {details}"

def check_documentation(summary: dict, profiling_dir: Path) -> tuple[bool, str]:
    """Check 5: Power/perf curves documented per mode."""
    log_info("Check 5: Power/perf curves documentation...")

    # Check for report and plots
    report_path = profiling_dir / "multimode_profiling_report.md"
    plots_dir = profiling_dir / "plots"

    has_report = report_path.exists()
    has_plots = plots_dir.exists() and any(plots_dir.glob("*.png"))

    if has_report and has_plots:
        log_ok("  Comprehensive report with plots found")
        return True, "Power/perf curves documented in report and plots"
    else:
        missing = []
        if not has_report:
            missing.append("report")
        if not has_plots:
            missing.append("plots")
        log_err(f"  Missing documentation: {', '.join(missing)}")
        return False, f"Missing documentation: {', '.join(missing)}"

def check_all_modes_tested(summary: dict) -> tuple[bool, str]:
    """Check 6: All required modes (MAXN, 15W, 30W) were tested."""
    log_info("Check 6: All required nvpmodel modes tested...")

    required_modes = {"MAXN", "15W", "30W"}
    tested_modes = set(summary.get('modes', {}).keys())
    missing = required_modes - tested_modes

    if not missing:
        log_ok(f"  All required modes tested: {tested_modes}")
        return True, f"All required modes tested: {', '.join(sorted(tested_modes))}"
    else:
        log_err(f"  Missing modes: {missing}")
        return False, f"Missing required modes: {', '.join(sorted(missing))}"

def main():
    parser = argparse.ArgumentParser(
        description="Verify Q250-V3-Opti Power/Thermal validation acceptance criteria"
    )
    parser.add_argument(
        '--profiling-dir',
        type=Path,
        default=Path('/home/ubuntu/Q250-V3-Opti/profiling'),
        help='Directory containing profiling results'
    )
    parser.add_argument(
        '--verbose', '-v',
        action='store_true',
        help='Verbose output'
    )
    args = parser.parse_args()

    print("=" * 60)
    print("  Q250-V3-Opti Power/Thermal Acceptance Criteria Verification")
    print("=" * 60)
    print()

    # Load summary
    summary = load_summary(args.profiling_dir)
    if not summary:
        log_err(f"No profiling summary found in {args.profiling_dir}")
        log_err("Run multi-mode profiling first: sudo python3 profiling/power_thermal_profiling_multimode.py")
        return 2

    all_passed = True
    results = []

    # Run all checks
    checks = [
        ("All required modes tested", check_all_modes_tested),
        ("Zero throttle events at nominal mode", check_throttle_events),
        ("No thermal throttle below 85°C", check_thermal_thresholds),
        ("Power draw within spec per mode", check_power_budget),
        ("Frequency stability ±5%", check_frequency_stability),
        ("Power/perf curves documented", lambda s: check_documentation(s, args.profiling_dir)),
    ]

    for name, check_func in checks:
        passed, msg = check_func(summary)
        results.append((name, passed, msg))
        if not passed:
            all_passed = False
        print()

    # Summary
    print("=" * 60)
    print("  ACCEPTANCE CRITERIA SUMMARY")
    print("=" * 60)

    for name, passed, msg in results:
        status = "PASS" if passed else "FAIL"
        color = GREEN if passed else RED
        print(f"  {color}{status}{NC}: {name}")
        print(f"    {msg}")

    print()
    if all_passed:
        log_ok("ALL POWER/THERMAL ACCEPTANCE CRITERIA PASSED")
        print("Jetson Orin power/thermal envelope validated for production!")
        return 0
    else:
        log_err("ONE OR MORE POWER/THERMAL ACCEPTANCE CRITERIA FAILED")
        print("Review failed checks and remediate before production release.")
        return 1

if __name__ == '__main__':
    sys.exit(main())
