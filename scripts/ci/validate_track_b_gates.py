#!/usr/bin/env python3
"""
Track B Mandatory Quality Gates Validation
Enforces: All 5 gates MUST PASS — no exceptions, no dry-run overrides.

Usage:
    python3 scripts/ci/validate_track_b_gates.py \
        --gate1 profiling/dla_benchmark.csv \
        --gate2 tensorrt_models/calibration_cache_manifest.json \
        --gate3 profiling/tegrastats_gate4_60s.csv \
        --gate4 deploy_package/engine_manifest.json \
        --gate5 phase2_validation_results.json

Exit codes:
    0 = All gates PASS
    1 = Any gate FAIL
    2 = Missing evidence file
"""
import json
import csv
import sys
import argparse
from pathlib import Path


def validate_gate_b1_dla(csv_path: str) -> tuple[bool, str]:
    """Gate B1: DLA cores ≥ 1, execution context created, latency < 10ms"""
    path = Path(csv_path)
    if not path.exists():
        return False, f"File not found: {csv_path}"

    try:
        with open(path) as f:
            reader = csv.DictReader(f)
            rows = list(reader)
    except Exception as e:
        return False, f"CSV parse error: {e}"

    if len(rows) < 1:
        return False, "No DLA benchmark data rows"

    for i, row in enumerate(rows):
        try:
            cores = int(row.get('dla_cores_available', '0'))
            if cores < 1:
                return False, f"Row {i}: DLA cores < 1 ({cores})"

            ctx_created = row.get('execution_context_created', '').lower()
            if ctx_created != 'true':
                return False, f"Row {i}: DLA execution context not created ({ctx_created})"

            latency = float(row.get('inference_ms_avg', '999'))
            if latency >= 10.0:
                return False, f"Row {i}: DLA latency ≥ 10ms ({latency:.2f}ms)"

        except (ValueError, KeyError) as e:
            return False, f"Row {i}: Invalid data — {e}"

    return True, f"DLA: {len(rows)} engine(s) verified, cores ≥ 1, context created, latency < 10ms"


def validate_gate_b2_int8(json_path: str) -> tuple[bool, str]:
    """Gate B2: .calib cache exists, hash_match OR rtol < 1e-2"""
    path = Path(json_path)
    if not path.exists():
        return False, f"File not found: {json_path}"

    try:
        with open(path) as f:
            data = json.load(f)
    except Exception as e:
        return False, f"JSON parse error: {e}"

    cache_files = data.get('cache_files', [])
    if len(cache_files) < 1:
        return False, "No .calib cache files in manifest"

    regen = data.get('regeneration_test', {})
    hash_match = regen.get('hash_match', False)
    rtol_pass = regen.get('rtol_pass', False)
    rtol = regen.get('rtol', 1.0)

    if not (hash_match or rtol_pass):
        return False, f"Cache regeneration failed: hash_match={hash_match}, rtol_pass={rtol_pass}"

    if rtol >= 1e-2:
        return False, f"rtol ≥ 1e-2: {rtol:.6f}"

    return True, f"INT8 Cache: {len(cache_files)} cache(s), hash_match={hash_match}, rtol={rtol:.2e}"


def validate_gate_b3_thermal(csv_path: str) -> tuple[bool, str]:
    """Gate B3: 60+ samples, 0 throttling, max_temp ≤ 85°C"""
    path = Path(csv_path)
    if not path.exists():
        return False, f"File not found: {csv_path}"

    try:
        with open(path) as f:
            reader = csv.DictReader(f)
            rows = list(reader)
    except Exception as e:
        return False, f"CSV parse error: {e}"

    if len(rows) < 60:
        return False, f"Insufficient tegrastats samples: {len(rows)} < 60"

    throttle_count = 0
    max_temp = 0

    for row in rows:
        # Check throttle flag
        throttle = row.get('throttle_flag', row.get('THROTTLE', '0'))
        if throttle == '1' or throttle.lower() == 'true':
            throttle_count += 1

        # Extract temperatures from various possible columns
        for temp_key in ['temp_thermal_c', 'temp_gpu_c', 'temp_cpu_c', 'temp_pmic_c', 'temp_ao_c', 'temperature']:
            if temp_key in row:
                try:
                    temp = int(row[temp_key])
                    max_temp = max(max_temp, temp)
                except ValueError:
                    pass

    if throttle_count > 0:
        return False, f"Throttling events detected: {throttle_count}"

    if max_temp > 85:
        return False, f"Max temperature > 85°C: {max_temp}°C"

    if max_temp == 0:
        return False, "No thermal data parsed from CSV"

    return True, f"Thermal: {len(rows)} samples, 0 throttling, max temp {max_temp}°C"


def validate_gate_b4_arm64(json_path: str) -> tuple[bool, str]:
    """Gate B4: aarch64, sm_87, ≥2 INT8 engines, CUDA lib ARM64"""
    path = Path(json_path)
    if not path.exists():
        return False, f"File not found: {json_path}"

    try:
        with open(path) as f:
            data = json.load(f)
    except Exception as e:
        return False, f"JSON parse error: {e}"

    # Verify architecture
    arch = data.get('host_architecture', '')
    if arch != 'aarch64':
        return False, f"Not ARM64 architecture: {arch}"

    # Verify compute capability
    cc = data.get('cuda_compute_capability', '')
    if cc != '8.7':
        return False, f"Not sm_87 compute capability: {cc}"

    # Verify INT8 engines
    engines = data.get('engines', [])
    int8_engines = [e for e in engines if e.get('precision') == 'INT8']
    if len(int8_engines) < 2:
        return False, f"INT8 engines < 2: {len(int8_engines)}"

    # Verify CUDA library architecture
    cuda_lib = data.get('cuda_library', {})
    lib_arch = cuda_lib.get('architecture', '')
    if lib_arch != 'aarch64':
        return False, f"CUDA library not ARM64: {lib_arch}"

    return True, f"ARM64: arch={arch}, cc={cc}, INT8 engines={len(int8_engines)}, lib_arch={lib_arch}"


def validate_gate_b5_integration(json_path: str) -> tuple[bool, str]:
    """Gate B5: All 6 gates PASS, stop_condition set"""
    path = Path(json_path)
    if not path.exists():
        return False, f"File not found: {json_path}"

    try:
        with open(path) as f:
            data = json.load(f)
    except Exception as e:
        return False, f"JSON parse error: {e}"

    summary = data.get('summary', {})
    failed = summary.get('failed', -1)
    all_pass = summary.get('all_gates_pass', False)
    stop_condition = summary.get('stop_condition', '')

    if failed != 0:
        return False, f"Gates failed: {failed}"

    if not all_pass:
        return False, "Not all gates PASS (all_gates_pass=false)"

    if 'Track B PASS' not in stop_condition:
        return False, f"Stop condition not met: '{stop_condition}'"

    return True, f"Integration: {summary.get('passed', 0)} gates PASS, stop_condition='{stop_condition}'"


def main():
    parser = argparse.ArgumentParser(
        description='Validate Track B Mandatory Quality Gates',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python3 validate_track_b_gates.py \
    --gate1 profiling/dla_benchmark.csv \
    --gate2 tensorrt_models/calibration_cache_manifest.json \
    --gate3 profiling/tegrastats_gate4_60s.csv \
    --gate4 deploy_package/engine_manifest.json \
    --gate5 phase2_validation_results.json

  # In CI (GitHub Actions):
  - name: Validate Track B Gates
    run: python3 scripts/ci/validate_track_b_gates.py ${{ matrix.evidence_args }}
"""
    )
    parser.add_argument('--gate1', required=True, help='DLA benchmark CSV (Gate B1)')
    parser.add_argument('--gate2', required=True, help='INT8 cache manifest JSON (Gate B2)')
    parser.add_argument('--gate3', required=True, help='Thermal CSV (Gate B3)')
    parser.add_argument('--gate4', required=True, help='Engine manifest JSON (Gate B4)')
    parser.add_argument('--gate5', required=True, help='Phase 2 validation results JSON (Gate B5)')
    parser.add_argument('--json-output', action='store_true', help='Output results as JSON')

    args = parser.parse_args()

    validators = [
        ("Gate B1 (DLA Execution)", lambda: validate_gate_b1_dla(args.gate1)),
        ("Gate B2 (Native INT8 .calib Cache)", lambda: validate_gate_b2_int8(args.gate2)),
        ("Gate B3 (Power/Thermal MAXN)", lambda: validate_gate_b3_thermal(args.gate3)),
        ("Gate B4 (ARM64 sm_87 Engine Build/Deploy)", lambda: validate_gate_b4_arm64(args.gate4)),
        ("Gate B5 (System Integration --full)", lambda: validate_gate_b5_integration(args.gate5)),
    ]

    results = {}
    all_pass = True

    for name, validator in validators:
        try:
            passed, message = validator()
            results[name] = {"status": "PASS" if passed else "FAIL", "message": message}
            if passed:
                print(f"✅ {name}: PASS — {message}")
            else:
                print(f"❌ {name}: FAIL — {message}")
                all_pass = False
        except Exception as e:
            results[name] = {"status": "ERROR", "message": str(e)}
            print(f"💥 {name}: ERROR — {e}")
            all_pass = False

    if args.json_output:
        print(json.dumps({"all_gates_pass": all_pass, "gates": results}, indent=2))

    if all_pass:
        print("\n🎉 ALL 5 MANDATORY TRACK B QUALITY GATES PASSED")
        sys.exit(0)
    else:
        print("\n💥 TRACK B MANDATORY QUALITY GATE FAILURE — DEPLOYMENT BLOCKED")
        sys.exit(1)


if __name__ == '__main__':
    main()