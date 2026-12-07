#!/usr/bin/env python3
# =============================================================================
# Q250-V3-Opti: CI helper — tegrastats log to CSV converter
# Parses tegrastats output and converts to structured CSV for analysis.
# Track B Gate B3: Power/Thermal Profiling at MAXN
# =============================================================================
import argparse
import re
import sys
from pathlib import Path
import csv


def parse_tegrastats_line(line: str) -> dict:
    """
    Parse a single tegrastats line into structured fields.
    
    Typical tegrastats output format:
    RAM 1592/7836MB (lfb 456x4MB) SWAP 0/3918MB (cached 0MB) 
    CPU [0%@345,0%@345,0%@345,0%@345,0%@345,0%@345,0%@345,0%@345] 
    EMC_FREQ 0% GR3D_FREQ 0% PLL@38.5C CPU@37.5C PMIC@100C AO@38.5C GPU@37.5C thermal@37.0C VDD_IN 1234/1234 VDD_CPU_GPU_CV 456/456 VDD_SOC 789/789
    
    We extract: timestamp, RAM usage, SWAP, CPU freqs, EMC_FREQ, GR3D_FREQ (GPU), 
    thermal zones, power rails
    """
    result = {}
    
    # Add timestamp (we'll use line number or current time)
    result['raw_line'] = line.strip()
    
    # RAM
    ram_match = re.search(r'RAM\s+(\d+)/(\d+)MB', line)
    if ram_match:
        result['ram_used_mb'] = int(ram_match.group(1))
        result['ram_total_mb'] = int(ram_match.group(2))
    
    # SWAP
    swap_match = re.search(r'SWAP\s+(\d+)/(\d+)MB', line)
    if swap_match:
        result['swap_used_mb'] = int(swap_match.group(1))
        result['swap_total_mb'] = int(swap_match.group(2))
    
    # CPU frequencies - format: CPU [0%@345,0%@345,...]
    cpu_match = re.search(r'CPU\s*\[([^\]]+)\]', line)
    if cpu_match:
        cpu_data = cpu_match.group(1)
        cpu_entries = cpu_data.split(',')
        for i, entry in enumerate(cpu_entries):
            entry = entry.strip()
            freq_match = re.search(r'(\d+)%@(\d+)', entry)
            if freq_match:
                result[f'cpu{i}_usage_pct'] = int(freq_match.group(1))
                result[f'cpu{i}_freq_mhz'] = int(freq_match.group(2))
    
    # EMC frequency
    emc_match = re.search(r'EMC_FREQ\s+(\d+)%', line)
    if emc_match:
        result['emc_freq_pct'] = int(emc_match.group(1))
    
    # GR3D frequency (GPU)
    gr3d_match = re.search(r'GR3D_FREQ\s+(\d+)%', line)
    if gr3d_match:
        result['gpu_freq_pct'] = int(gr3d_match.group(1))
    
    # Thermal zones - format: NAME@TEMP.C
    thermal_matches = re.findall(r'(\w+)@([\d.]+)C', line)
    for name, temp in thermal_matches:
        result[f'thermal_{name}_c'] = float(temp)
    
    # Power rails - format: VDD_XXXX YYYY/YYYY
    power_matches = re.findall(r'(VDD_[A-Z0-9_]+)\s+(\d+)/(\d+)', line)
    for rail, val1, val2 in power_matches:
        result[f'power_{rail}_mw'] = int(val1)  # instantaneous
        result[f'power_{rail}_avg_mw'] = int(val2)  # average
    
    return result


def convert_tegrastats_to_csv(input_path: Path, output_path: Path) -> int:
    """Convert tegrastats log file to CSV."""
    
    if not input_path.exists():
        print(f"[FAIL] Input file not found: {input_path}")
        return 1
    
    print(f"[INFO] Reading tegrastats log: {input_path}")
    
    with open(input_path, 'r') as f:
        lines = f.readlines()
    
    if not lines:
        print("[WARN] Input file is empty")
        return 1
    
    # Parse all lines
    parsed_data = []
    for i, line in enumerate(lines):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        parsed = parse_tegrastats_line(line)
        parsed['line_number'] = i
        parsed_data.append(parsed)
    
    if not parsed_data:
        print("[WARN] No valid tegrastats lines found")
        return 1
    
    # Determine all possible columns
    all_keys = set()
    for entry in parsed_data:
        all_keys.update(entry.keys())
    
    # Order columns logically
    priority_keys = [
        'line_number', 'ram_used_mb', 'ram_total_mb', 
        'swap_used_mb', 'swap_total_mb',
        'emc_freq_pct', 'gpu_freq_pct',
    ]
    
    # Add CPU keys
    cpu_keys = sorted([k for k in all_keys if k.startswith('cpu') and ('usage' in k or 'freq' in k)])
    
    # Add thermal keys
    thermal_keys = sorted([k for k in all_keys if k.startswith('thermal_')])
    
    # Add power keys
    power_keys = sorted([k for k in all_keys if k.startswith('power_')])
    
    # Remaining keys
    other_keys = sorted([k for k in all_keys 
                        if k not in priority_keys + cpu_keys + thermal_keys + power_keys 
                        and k != 'raw_line'])
    
    ordered_keys = priority_keys + cpu_keys + thermal_keys + power_keys + other_keys + ['raw_line']
    
    # Write CSV
    print(f"[INFO] Writing CSV: {output_path} ({len(parsed_data)} rows, {len(ordered_keys)} columns)")
    
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_path, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=ordered_keys)
        writer.writeheader()
        for row in parsed_data:
            writer.writerow(row)
    
    print(f"[OK] CSV written successfully")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Convert tegrastats log to CSV for analysis"
    )
    parser.add_argument("--input", required=True, help="Path to tegrastats log file")
    parser.add_argument("--output", required=True, help="Path to output CSV file")
    args = parser.parse_args()
    
    return convert_tegrastats_to_csv(Path(args.input), Path(args.output))


if __name__ == "__main__":
    sys.exit(main())

