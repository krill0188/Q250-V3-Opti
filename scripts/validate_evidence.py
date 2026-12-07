#!/usr/bin/env python3
"""
Track B Minimum Acceptance Evidence Validator

Validates all 5 evidence categories produced by Track B validation on Jetson Orin.
Run this in CI after artifact upload to confirm Track B PASS.

Usage:
    python3 scripts/validate_evidence.py \
        --results phase2_validation_results.json \
        --summary phase2_validation_summary.csv \
        --dla profiling/dla_benchmark.csv \
        --thermal profiling/tegrastats_gate4_60s.csv \
        --calibration tensorrt_models/calibration_cache_manifest.json \
        --engine deploy_package/engine_manifest.json \
        --manifest deploy_package/MANIFEST_PHASE2.txt

Exit codes:
    0 - All evidence valid (Track B PASS)
    1 - Evidence validation failed (Track B FAIL)
    2 - Missing required evidence files
"""

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


class EvidenceValidator:
    def __init__(self, verbose: bool = False):
        self.verbose = verbose
        self.errors: List[str] = []
        self.warnings: List[str] = []
        self.checks_passed = 0
        self.checks_total = 0

    def log(self, msg: str):
        if self.verbose:
            print(f"  {msg}")

    def check(self, condition: bool, error_msg: str, warning_msg: str = None):
        self.checks_total += 1
        if condition:
            self.checks_passed += 1
            self.log(f"✓ {error_msg}")
        else:
            self.errors.append(error_msg)
            self.log(f"✗ {error_msg}")
        if warning_msg and not condition:
            self.warnings.append(warning_msg)

    def warn(self, msg: str):
        self.warnings.append(msg)
        self.log(f"⚠ {msg}")

    def validate_dla_evidence(self, core_count_path: Path, benchmark_path: Path) -> bool:
        """Validate Evidence 1: DLA Core Count + Benchmark CSV"""
        self.log("=== Validating DLA Evidence ===")
        all_ok = True

        # Check core count file
        if not core_count_path.exists():
            self.check(False, f"DLA core count file not found: {core_count_path}")
            return False

        try:
            core_count = int(core_count_path.read_text().strip())
            self.check(core_count >= 1, f"DLA cores >= 1 (found: {core_count})",
                       "DLA cores should be >= 1 on Jetson AGX Orin")
            all_ok = all_ok and core_count >= 1
        except ValueError:
            self.check(False, f"DLA core count file contains non-integer: {core_count_path.read_text()}")
            return False

        # Check benchmark CSV
        if not benchmark_path.exists():
            self.check(False, f"DLA benchmark CSV not found: {benchmark_path}")
            return False

        try:
            with open(benchmark_path) as f:
                reader = csv.DictReader(f)
                rows = list(reader)

            self.check(len(rows) >= 1, f"DLA benchmark has >= 1 row (found: {len(rows)})")

            required_cols = ['engine_name', 'layer_count', 'dla_cores_available',
                           'execution_context_created', 'inference_ms_avg', 'fps']
            for col in required_cols:
                self.check(col in reader.fieldnames, f"DLA benchmark has required column: {col}")

            for row in rows:
                self.check(row['execution_context_created'].lower() == 'true',
                          f"DLA execution context created for {row['engine_name']}")
                try:
                    latency = float(row['inference_ms_avg'])
                    self.check(latency < 10.0, f"DLA inference latency < 10ms (found: {latency:.2f}ms)")
                except (ValueError, KeyError):
                    self.check(False, f"Invalid inference_ms_avg in row: {row}")

        except Exception as e:
            self.check(False, f"Failed to parse DLA benchmark CSV: {e}")
            all_ok = False

        return all_ok

    def validate_calibration_evidence(self, manifest_path: Path) -> bool:
        """Validate Evidence 2: .calib Cache Verification"""
        self.log("=== Validating Calibration Cache Evidence ===")
        all_ok = True

        if not manifest_path.exists():
            self.check(False, f"Calibration cache manifest not found: {manifest_path}")
            return False

        try:
            with open(manifest_path) as f:
                manifest = json.load(f)

            # Check required fields
            required_fields = ['generated_at', 'cache_files', 'regeneration_test']
            for field in required_fields:
                self.check(field in manifest, f"Manifest has required field: {field}")

            # Check cache files
            cache_files = manifest.get('cache_files', [])
            self.check(len(cache_files) >= 1, f"At least 1 cache file (found: {len(cache_files)})")

            percentile_cache = None
            entropy_cache = None
            for cf in cache_files:
                if cf.get('method') == 'percentile':
                    percentile_cache = cf
                elif cf.get('method') == 'entropy':
                    entropy_cache = cf

            self.check(percentile_cache is not None, "Percentile calibration cache present")
            self.check(entropy_cache is not None, "Entropy calibration cache present")

            # Check regeneration test
            regen = manifest.get('regeneration_test', {})
            self.check(regen.get('hash_match') is True or regen.get('rtol_pass') is True,
                      "Cache regeneration: hash match OR rtol < 1e-2")

            if 'rtol' in regen:
                rtol = regen['rtol']
                self.check(rtol < 1e-2, f"rtol < 1e-2 (found: {rtol})")

        except Exception as e:
            self.check(False, f"Failed to parse calibration manifest: {e}")
            all_ok = False

        return all_ok

    def validate_thermal_evidence(self, log_path: Path, csv_path: Path, power_mode_path: Path) -> bool:
        """Validate Evidence 3: tegrastats Logs"""
        self.log("=== Validating Thermal/Power Evidence ===")
        all_ok = True

        # Check power mode
        if not power_mode_path.exists():
            self.warn(f"Power mode verification file not found: {power_mode_path}")
        else:
            content = power_mode_path.read_text()
            self.check('MAXN' in content.upper() or 'MODE 0' in content.upper(),
                      "Power mode is MAXN (mode 0)")

        # Check tegrastats log
        if not log_path.exists():
            self.check(False, f"tegrastats log not found: {log_path}")
            return False

        log_lines = log_path.read_text().strip().split('\n')
        self.check(len(log_lines) >= 60, f"tegrastats has >= 60 samples (found: {len(log_lines)})")

        # Check for throttling
        throttle_count = sum(1 for line in log_lines if 'THROTTLE' in line.upper())
        self.check(throttle_count == 0, f"Zero throttling events (found: {throttle_count})")

        # Check CSV
        if not csv_path.exists():
            self.check(False, f"tegrastats CSV not found: {csv_path}")
            return False

        try:
            with open(csv_path) as f:
                reader = csv.DictReader(f)
                rows = list(reader)

            self.check(len(rows) >= 60, f"CSV has >= 60 rows (found: {len(rows)})")

            required_cols = ['timestamp', 'temp_gpu_c', 'temp_cpu_c', 'throttle_flag']
            for col in required_cols:
                self.check(col in reader.fieldnames, f"CSV has required column: {col}")

            max_temp = 0
            for row in rows:
                try:
                    gpu_temp = int(row.get('temp_gpu_c', 0))
                    cpu_temp = int(row.get('temp_cpu_c', 0))
                    max_temp = max(max_temp, gpu_temp, cpu_temp)

                    throttle = row.get('throttle_flag', '0')
                    self.check(throttle == '0', f"No throttle flag in row (found: {throttle})")
                except (ValueError, KeyError):
                    pass

            self.check(max_temp <= 85, f"Max temperature <= 85°C (found: {max_temp}°C)")

        except Exception as e:
            self.check(False, f"Failed to parse tegrastats CSV: {e}")
            all_ok = False

        return all_ok

    def validate_engine_evidence(self, manifest_path: Path, arch_path: Path) -> bool:
        """Validate Evidence 4: ARM64 sm_87 Engine Verification"""
        self.log("=== Validating ARM64 Engine Evidence ===")
        all_ok = True

        # Check architecture verification
        if not arch_path.exists():
            self.warn(f"Architecture verification file not found: {arch_path}")
        else:
            content = arch_path.read_text()
            self.check('aarch64' in content.lower() or 'arm' in content.lower(),
                      "Library architecture is ARM64/aarch64")
            self.check('sm_87' in content.lower() or '8.7' in content,
                      "CUDA architecture is sm_87")

        # Check engine manifest
        if not manifest_path.exists():
            self.check(False, f"Engine manifest not found: {manifest_path}")
            return False

        try:
            with open(manifest_path) as f:
                manifest = json.load(f)

            # Check host architecture
            self.check(manifest.get('host_architecture') == 'aarch64',
                      "Host architecture is aarch64")
            self.check(manifest.get('cuda_compute_capability') == '8.7',
                      "CUDA compute capability is 8.7")

            # Check engines
            engines = manifest.get('engines', [])
            int8_engines = [e for e in engines if e.get('precision') == 'INT8']
            self.check(len(int8_engines) >= 2, f"At least 2 INT8 engines (found: {len(int8_engines)})")

            for engine in engines:
                self.check('sha256' in engine and len(engine['sha256']) == 64,
                          f"Engine {engine['name']} has valid SHA256")
                self.check(engine.get('layers', 0) > 0,
                          f"Engine {engine['name']} has layers > 0")

            # Check CUDA library
            cuda_lib = manifest.get('cuda_library', {})
            self.check(cuda_lib.get('architecture') == 'aarch64',
                      "CUDA library is ARM64")
            self.check(cuda_lib.get('cuda_arch') == 'sm_87',
                      "CUDA library built for sm_87")

            required_symbols = ['launch_geometric_dive', 'launch_spiral_dive',
                              'launch_sine_dive', 'launch_jink', 'launch_lut_interpolate',
                              'get_trajectory_backend']
            for sym in required_symbols:
                self.check(sym in cuda_lib.get('symbols_exported', []),
                          f"CUDA library exports required symbol: {sym}")

        except Exception as e:
            self.check(False, f"Failed to parse engine manifest: {e}")
            all_ok = False

        return all_ok

    def validate_pipeline_evidence(self, results_path: Path, summary_path: Path, manifest_path: Path) -> bool:
        """Validate Evidence 5: Full Pipeline CSV/JSON"""
        self.log("=== Validating Full Pipeline Evidence ===")
        all_ok = True

        # Check validation results JSON
        if not results_path.exists():
            self.check(False, f"Validation results not found: {results_path}")
            return False

        try:
            with open(results_path) as f:
                results = json.load(f)

            # Check all 6 gates PASS
            gates = results.get('gates', [])
            self.check(len(gates) == 6, f"Exactly 6 gates (found: {len(gates)})")

            failed_gates = [g for g in gates if g.get('status') != 'PASS']
            self.check(len(failed_gates) == 0, f"All gates PASS (failed: {len(failed_gates)})")

            for gate in gates:
                self.check(gate.get('status') == 'PASS', f"Gate {gate['gate']}: {gate['name']} PASS")

            # Check summary
            summary = results.get('summary', {})
            self.check(summary.get('failed', 1) == 0, "Summary: 0 failed gates")
            self.check(summary.get('target_characteristic_dod') == '100%',
                      "Target Characteristic DoD: 100%")

        except Exception as e:
            self.check(False, f"Failed to parse validation results: {e}")
            all_ok = False

        # Check summary CSV
        if not summary_path.exists():
            self.check(False, f"Validation summary CSV not found: {summary_path}")
            return False

        try:
            with open(summary_path) as f:
                reader = csv.DictReader(f)
                rows = list(reader)

            self.check(len(rows) == 6, f"Summary CSV has 6 rows (found: {len(rows)})")

            for row in rows:
                self.check(row.get('status') == 'PASS', f"Gate {row['gate']} PASS in CSV")

        except Exception as e:
            self.check(False, f"Failed to parse summary CSV: {e}")
            all_ok = False

        # Check deploy manifest
        if not manifest_path.exists():
            self.check(False, f"Deploy manifest not found: {manifest_path}")
            return False

        manifest_content = manifest_path.read_text()
        self.check('SHA256' in manifest_content, "Manifest contains SHA256 hashes")
        self.check('aarch64' in manifest_content.lower() or 'arm64' in manifest_content.lower(),
                  "Manifest confirms ARM64 architecture")

        return all_ok

    def validate_all(self, args) -> bool:
        """Run all evidence validations"""
        print("=" * 60)
        print("Track B Minimum Acceptance Evidence Validation")
        print("=" * 60)

        all_valid = True

        # Evidence 1: DLA
        if args.dla and args.dla_core:
            all_valid &= self.validate_dla_evidence(Path(args.dla_core), Path(args.dla))
        else:
            self.errors.append("Missing DLA evidence files (--dla and --dla-core required)")
            all_valid = False

        # Evidence 2: Calibration
        if args.calibration:
            all_valid &= self.validate_calibration_evidence(Path(args.calibration))
        else:
            self.errors.append("Missing calibration evidence (--calibration required)")
            all_valid = False

        # Evidence 3: Thermal
        if args.thermal and args.thermal_log and args.power_mode:
            all_valid &= self.validate_thermal_evidence(Path(args.thermal_log), Path(args.thermal), Path(args.power_mode))
        else:
            self.errors.append("Missing thermal evidence (--thermal, --thermal-log, --power-mode required)")
            all_valid = False

        # Evidence 4: Engine
        if args.engine and args.architecture:
            all_valid &= self.validate_engine_evidence(Path(args.engine), Path(args.architecture))
        else:
            self.errors.append("Missing engine evidence (--engine and --architecture required)")
            all_valid = False

        # Evidence 5: Pipeline
        if args.results and args.summary and args.manifest:
            all_valid &= self.validate_pipeline_evidence(Path(args.results), Path(args.summary), Path(args.manifest))
        else:
            self.errors.append("Missing pipeline evidence (--results, --summary, --manifest required)")
            all_valid = False

        # Summary
        print("\n" + "=" * 60)
        print(f"Validation Summary: {self.checks_passed}/{self.checks_total} checks passed")
        print("=" * 60)

        if self.warnings:
            print("\nWarnings:")
            for w in self.warnings:
                print(f"  ⚠ {w}")

        if self.errors:
            print("\nErrors:")
            for e in self.errors:
                print(f"  ✗ {e}")
            print("\n❌ Track B Evidence Validation: FAILED")
            return False
        else:
            print("\n✅ Track B Evidence Validation: PASSED")
            print("   All minimum acceptance evidence verified.")
            return True


def main():
    parser = argparse.ArgumentParser(
        description="Validate Track B minimum acceptance evidence",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python3 validate_evidence.py \\
    --results phase2_validation_results.json \\
    --summary phase2_validation_summary.csv \\
    --dla profiling/dla_benchmark.csv \\
    --dla-core profiling/dla_core_count.txt \\
    --thermal profiling/tegrastats_gate4_60s.csv \\
    --thermal-log profiling/tegrastats_gate4_60s.log \\
    --power-mode profiling/power_mode_verification.txt \\
    --calibration tensorrt_models/calibration_cache_manifest.json \\
    --engine deploy_package/engine_manifest.json \\
    --architecture build/architecture_verification.txt \\
    --manifest deploy_package/MANIFEST_PHASE2.txt
        """
    )

    # Evidence 1: DLA
    parser.add_argument('--dla', help='DLA benchmark CSV path')
    parser.add_argument('--dla-core', help='DLA core count file path')

    # Evidence 2: Calibration
    parser.add_argument('--calibration', help='Calibration cache manifest JSON path')

    # Evidence 3: Thermal
    parser.add_argument('--thermal', help='tegrastats CSV path')
    parser.add_argument('--thermal-log', help='tegrastats raw log path')
    parser.add_argument('--power-mode', help='Power mode verification file path')

    # Evidence 4: Engine
    parser.add_argument('--engine', help='Engine manifest JSON path')
    parser.add_argument('--architecture', help='Architecture verification file path')

    # Evidence 5: Pipeline
    parser.add_argument('--results', help='Validation results JSON path')
    parser.add_argument('--summary', help='Validation summary CSV path')
    parser.add_argument('--manifest', help='Deploy manifest file path')

    parser.add_argument('-v', '--verbose', action='store_true', help='Verbose output')

    args = parser.parse_args()

    validator = EvidenceValidator(verbose=args.verbose)
    success = validator.validate_all(args)

    sys.exit(0 if success else 1)


if __name__ == '__main__':
    main()