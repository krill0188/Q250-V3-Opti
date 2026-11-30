#!/usr/bin/env python3
# =============================================================================
# Q250-V3-Opti: tegrastats Log Analyzer — Thermal Delta Computation
# =============================================================================
# Parses tegrastats power/thermal logs and computes:
#   - Baseline-to-final temperature delta per thermal zone
#   - Peak power draw estimates (CPU, GPU)
#   - Temperature trends during profiling window
#
# Usage:
#   python3 analyze_thermal.py <tegrastats_log> [--baseline <baseline_file>] [--final <final_file>]
# =============================================================================

import argparse
from collections import defaultdict
from datetime import datetime
from pathlib import Path
import re
import sys


def parse_args():
    p = argparse.ArgumentParser(
        description="Analyze tegrastats power/thermal log and compute thermal delta"
    )
    p.add_argument("tegrastats_log", help="Path to tegrastats log file")
    p.add_argument(
        "--baseline",
        help="Path to baseline thermal readings file",
    )
    p.add_argument(
        "--final",
        help="Path to final thermal readings file",
    )
    p.add_argument(
        "--output-dir",
        default=".",
        help="Directory for output analysis files",
    )
    return p.parse_args()


def parse_tegrastats_line(line):
    """Parse a single tegrastats line into structured fields.

    tegrastats lines look like:
    RAM 1234/16384MB (lfb 123kB) SWAP 100/4096MB (cached 200kB) \
    CPU [45%@1200MHz,30%@1200MHz,...] GR3D_FREQ 50% \
    PLL@... CPU_... [ ... ] \
    T@... T@... T@...
    """
    fields = {}

    # RAM
    ram_match = re.search(r"RAM\s+(\d+)/(\d+)MB", line)
    if ram_match:
        fields["ram_used_mb"] = int(ram_match.group(1))
        fields["ram_total_mb"] = int(ram_match.group(2))

    # CPU usage per core
    cpu_match = re.search(r"CPU\s+\[(.*?)\]", line)
    if cpu_match:
        cores = []
        for core in cpu_match.group(1).split(","):
            pct_match = re.match(r"(\d+)%@", core.strip())
            freq_match = re.search(r"@(\d+)MHz", core.strip())
            cores.append(
                {
                    "percent": int(pct_match.group(1)) if pct_match else None,
                    "freq_mhz": int(freq_match.group(1)) if freq_match else None,
                }
            )
        fields["cpu_cores"] = cores

    # GPU (GR3D)
    gr3d_match = re.search(r"GR3D_FREQ\s+(\d+)%", line)
    if gr3d_match:
        fields["gr3d_percent"] = int(gr3d_match.group(1))

    # Temperatures: T@sensor temp, e.g., "T@1234 45C" or various formats
    temp_matches = re.findall(r"T[@:\s]+([^:\s]+)\s*(\d+)C", line)
    if temp_matches:
        fields["temperatures"] = [{"sensor": s, "temp_c": int(t)} for s, t in temp_matches]

    # Power: various rail readings
    power_match = re.search(r"POWER\s+\[(.*?)\]", line)
    if power_match:
        fields["power_rails"] = power_match.group(1)

    return fields


def parse_tegrastats_log(log_path):
    """Parse the entire tegrastats log file."""
    records = []
    with open(log_path, "r", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parsed = parse_tegrastats_line(line)
            if parsed:
                records.append(parsed)
    return records


def compute_thermal_stats(records):
    """Compute statistics from parsed tegrastats records."""
    stats = {
        "num_records": len(records),
        "cpu_avg_percent": [],
        "cpu_max_percent": [],
        "gr3d_avg_percent": None,
        "gr3d_max_percent": None,
        "temperatures": defaultdict(list),
        "ram_max_mb": 0,
    }

    if not records:
        return stats

    # CPU per-core stats
    num_cores = len(records[0].get("cpu_cores", []))
    for i in range(num_cores):
        percents = [
            r["cpu_cores"][i]["percent"]
            for r in records
            if "cpu_cores" in r
            and i < len(r["cpu_cores"])
            and r["cpu_cores"][i]["percent"] is not None
        ]
        if percents:
            stats["cpu_avg_percent"].append(sum(percents) / len(percents))
            stats["cpu_max_percent"].append(max(percents))

    # GR3D stats
    gr3d_vals = [r["gr3d_percent"] for r in records if "gr3d_percent" in r]
    if gr3d_vals:
        stats["gr3d_avg_percent"] = sum(gr3d_vals) / len(gr3d_vals)
        stats["gr3d_max_percent"] = max(gr3d_vals)

    # Temperature stats per sensor
    for r in records:
        for t in r.get("temperatures", []):
            stats["temperatures"][t["sensor"]].append(t["temp_c"])

    # RAM max
    ram_vals = [r["ram_used_mb"] for r in records if "ram_used_mb" in r]
    if ram_vals:
        stats["ram_max_mb"] = max(ram_vals)

    return stats


def parse_thermal_file(filepath):
    """Parse a baseline/final thermal file.

    Accepts formats produced by power_thermal_profile.sh:
      '  zone_type: 45.0°C (45000 millidegrees)'
    or a simple colon format:
      'zone_type: 45000'
    """
    zones = {}
    if not filepath or not Path(filepath).exists():
        return zones
    with open(filepath, "r") as f:
        for line in f:
            stripped = line.strip()
            if not stripped or stripped.startswith("===") or stripped.startswith("Timestamp"):
                continue
            # Format: '  zone_type: 45.0°C (45000 millidegrees)'
            m2 = re.match(r"^\s*(\S+):\s+[\d.]+°C\s+\((\d+)\s+millidegrees\)", line)
            if m2:
                zones[m2.group(1)] = int(m2.group(2))
                continue
            # Format: 'zone_type: 45000'
            m = re.match(r"^(\S+):\s+(\d+)$", stripped)
            if m:
                zones[m.group(1)] = int(m.group(2))
    return zones


def compute_thermal_delta(baseline_zones, final_zones):
    """Compute delta between baseline and final thermal readings."""
    delta = {}
    all_zones = set(baseline_zones.keys()) | set(final_zones.keys())
    for zone in all_zones:
        b = baseline_zones.get(zone)
        f = final_zones.get(zone)
        if b is not None and f is not None:
            delta[zone] = {
                "baseline_md": b,
                "final_md": f,
                "delta_md": f - b,
                "delta_c": (f - b) / 1000.0,
            }
        elif f is not None:
            delta[zone] = {
                "baseline_md": None,
                "final_md": f,
                "delta_md": None,
                "delta_c": None,
            }
    return delta


def write_report(stats, delta, output_path):
    """Write human-readable analysis report."""
    lines = []
    lines.append("=" * 60)
    lines.append(" Q250-V3-Opti Power/Thermal Analysis Report")
    lines.append("=" * 60)
    lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S UTC')}")
    lines.append("")

    # tegrastats stats
    lines.append("-" * 60)
    lines.append("tegrastats Statistics")
    lines.append("-" * 60)
    lines.append(f"Total records: {stats['num_records']}")
    lines.append("")

    if stats["cpu_avg_percent"]:
        lines.append("CPU Core Utilization:")
        for i, (avg, mx) in enumerate(zip(stats["cpu_avg_percent"], stats["cpu_max_percent"])):
            lines.append(f"  Core {i}: avg={avg:.1f}%  max={mx}%")
        lines.append("")

    if stats["gr3d_avg_percent"] is not None:
        lines.append(
            f"GPU (GR3D): avg={stats['gr3d_avg_percent']:.1f}%  "
            f"max={stats['gr3d_max_percent']}%"
        )
        lines.append("")

    if stats["temperatures"]:
        lines.append("Temperature Sensors (from tegrastats):")
        for sensor, temps in sorted(stats["temperatures"].items()):
            if temps:
                lines.append(
                    f"  {sensor}: min={min(temps)}°C  "
                    f"max={max(temps)}°C  "
                    f"avg={sum(temps)/len(temps):.1f}°C  "
                    f"samples={len(temps)}"
                )
        lines.append("")

    if stats["ram_max_mb"] > 0:
        lines.append(f"Peak RAM usage: {stats['ram_max_mb']} MB")
        lines.append("")

    # Thermal delta
    lines.append("-" * 60)
    lines.append("Baseline-to-Final Thermal Delta")
    lines.append("-" * 60)
    if not delta:
        lines.append("No thermal zone data available for delta comparison.")
    else:
        for zone in sorted(delta.keys()):
            d = delta[zone]
            b_c = f"{d['baseline_md']/1000:.1f}°C" if d["baseline_md"] is not None else "N/A"
            f_c = f"{d['final_md']/1000:.1f}°C" if d["final_md"] is not None else "N/A"
            if d["delta_c"] is not None:
                sign = "+" if d["delta_c"] >= 0 else ""
                lines.append(
                    f"  {zone}: baseline={b_c}  final={f_c}  "
                    f"delta={sign}{d['delta_c']:.1f}°C ({d['delta_md']:+d} md)"
                )
            else:
                lines.append(f"  {zone}: baseline={b_c}  final={f_c}  delta=N/A")
    lines.append("")
    lines.append("=" * 60)

    report = "\n".join(lines)
    print(report)

    if output_path:
        with open(output_path, "w") as f:
            f.write(report)
        print(f"\nReport saved to: {output_path}")


def main():
    args = parse_args()

    log_path = Path(args.tegrastats_log)
    if not log_path.exists():
        print(f"ERROR: tegrastats log not found: {log_path}", file=sys.stderr)
        sys.exit(1)

    # Parse tegrastats log
    records = parse_tegrastats_log(log_path)
    stats = compute_thermal_stats(records)

    # Parse baseline/final thermal files
    baseline_zones = parse_thermal_file(args.baseline)
    final_zones = parse_thermal_file(args.final)
    delta = compute_thermal_delta(baseline_zones, final_zones)

    # Output
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "thermal_analysis_report.txt"
    write_report(stats, delta, report_path)


if __name__ == "__main__":
    main()
