#!/usr/bin/env python3
"""Validate gate_results.json against Track A/Track B schema with false-positive prevention.

This script is run in CI summary job to prevent false positives:
- In 'functional' mode (Track A): all 8 gates MUST have validation_mode='functional' and status='PASS' with evidence
- In 'target' mode (Track B): all 5 critical gates MUST have validation_mode='target' and status='PASS' with evidence
- In 'dry_run' mode: all_gates_pass MUST be false, all_gates_executed MUST be false, status='dry_run_validated' for all gates
- In 'static' mode (legacy): all_gates_pass MUST be false, all_gates_executed MUST be false, blocker required

Dry-run gates are BLOCKED from passing CI: status "dry_run_validated" fails validation.

Usage: python3 scripts/ci/validate_gate_results.py <gate_results.json>
Exit codes: 0 = validation passed, 1 = validation failed
"""

import json
import sys
from pathlib import Path


SCHEMA = {
    "type": "object",
    "required": [
        "phase",
        "schema_version",
        "validation_mode",
        "generated_at",
        "execution_host",
        "gates_executed_locally",
        "gates_requires_docker_daemon",
        "gates_requires_aws_g5",
        "gates_requires_jetson_orin",
        "all_gates_executed",
        "all_gates_pass",
        "target",
        "cuda_arch",
        "gates",
        "blocker",
        "next_step",
    ],
    "properties": {
        "phase": {"type": "integer", "enum": [1, 2]},
        "schema_version": {"type": "string", "pattern": "^\\d+\\.\\d+\\.\\d+$"},
        "validation_mode": {"enum": ["functional", "target", "dry_run", "static"]},
        "generated_at": {"type": "string", "format": "date-time"},
        "all_gates_pass": {"type": "boolean"},
        "all_gates_executed": {"type": "boolean"},
        "gates": {
            "type": "array",
            "minItems": 5,
            "maxItems": 8,
            "items": {
                "type": "object",
                "required": ["gate", "name", "status", "validation_mode", "execution_host"],
                "properties": {
                    "gate": {"type": "integer", "minimum": 1, "maximum": 8},
                    "name": {"type": "string"},
                    "status": {"enum": ["PASS", "FAIL", "NOT_EXECUTABLE", "dry_run_validated"]},
                    "validation_mode": {"enum": ["functional", "target", "dry_run", "static"]},
                    "evidence": {"type": "string"},
                    "reason": {"type": "string"},
                    "static_verification": {"type": "string"},
                    "execution_host": {"type": "string"},
                    "duration_seconds": {"type": "number"},
                },
                "allOf": [
                    {
                        "if": {"properties": {"status": {"const": "PASS"}, "validation_mode": {"const": "functional"}}},
                        "then": {"required": ["evidence"]},
                    },
                    {
                        "if": {"properties": {"status": {"const": "PASS"}, "validation_mode": {"const": "target"}}},
                        "then": {"required": ["evidence"]},
                    },
                    {
                        "if": {"properties": {"status": {"const": "dry_run_validated"}}},
                        "then": {"required": ["evidence"]},
                    },
                    {
                        "if": {"properties": {"status": {"const": "NOT_EXECUTABLE"}}},
                        "then": {"required": ["reason"]},
                    },
                    {
                        "if": {"properties": {"validation_mode": {"const": "static"}}},
                        "then": {"required": ["static_verification"]},
                    },
                ],
            },
        },
        "track_a_enforcement": {
            "type": "object",
            "required": [
                "gpu_detection",
                "cuda_toolkit",
                "kernel_build",
                "backend_load",
                "ctest",
                "tensorrt_int8_entropy_percentile",
                "algorithm_comparison_percentile_ge_entropy",
                "tensorrt_version_pin_8_6_x",
                "symbol_integrity",
            ],
            "properties": {
                "gpu_detection": {"$ref": "#/$defs/enforcement_check"},
                "cuda_toolkit": {"$ref": "#/$defs/enforcement_check"},
                "kernel_build": {"$ref": "#/$defs/enforcement_check"},
                "backend_load": {"$ref": "#/$defs/enforcement_check"},
                "ctest": {"$ref": "#/$defs/enforcement_check"},
                "tensorrt_int8_entropy_percentile": {"$ref": "#/$defs/enforcement_check"},
                "algorithm_comparison_percentile_ge_entropy": {"$ref": "#/$defs/enforcement_check"},
                "tensorrt_version_pin_8_6_x": {"$ref": "#/$defs/enforcement_check"},
                "symbol_integrity": {"$ref": "#/$defs/enforcement_check"},
            },
        },
        "track_b_critical": {
            "type": "object",
            "required": [
                "dla_execution",
                "native_int8_calibration",
                "arm64_sm87_engine",
                "power_thermal_profiling",
                "system_integration",
            ],
            "properties": {
                "dla_execution": {"$ref": "#/$defs/enforcement_check"},
                "native_int8_calibration": {"$ref": "#/$defs/enforcement_check"},
                "arm64_sm87_engine": {"$ref": "#/$defs/enforcement_check"},
                "power_thermal_profiling": {"$ref": "#/$defs/enforcement_check"},
                "system_integration": {"$ref": "#/$defs/enforcement_check"},
            },
        },
        "int8_comparison": {
            "type": "object",
            "required": [
                "entropy_calibration",
                "percentile_99_9_calibration",
                "calibration_cache_roundtrip",
                "numerical_regression_fp32_vs_int8",
            ],
            "properties": {
                "entropy_calibration": {"$ref": "#/$defs/enforcement_check"},
                "percentile_99_9_calibration": {"$ref": "#/$defs/enforcement_check"},
                "calibration_cache_roundtrip": {"$ref": "#/$defs/enforcement_check"},
                "numerical_regression_fp32_vs_int8": {"$ref": "#/$defs/enforcement_check"},
            },
        },
        "blocker": {"type": ["string", "null"]},
        "next_step": {"type": "string"},
    },
    "$defs": {
        "enforcement_check": {
            "type": "object",
            "required": ["status", "validation_mode", "execution_host"],
            "properties": {
                "status": {"enum": ["PASS", "FAIL", "NOT_EXECUTABLE", "CONFIG_VERIFIED_NOT_EXECUTED", "dry_run_validated"]},
                "validation_mode": {"enum": ["functional", "target", "dry_run", "static"]},
                "evidence": {"type": "string"},
                "reason": {"type": "string"},
                "static_verification": {"type": "string"},
                "execution_host": {"type": "string"},
            },
            "allOf": [
                {
                    "if": {"properties": {"status": {"const": "PASS"}, "validation_mode": {"const": "functional"}}},
                    "then": {"required": ["evidence"]},
                },
                {
                    "if": {"properties": {"status": {"const": "PASS"}, "validation_mode": {"const": "target"}}},
                    "then": {"required": ["evidence"]},
                },
                {
                    "if": {"properties": {"status": {"const": "dry_run_validated"}}},
                    "then": {"required": ["evidence"]},
                },
                {
                    "if": {"properties": {"status": {"const": "NOT_EXECUTABLE"}}},
                    "then": {"required": ["reason"]},
                },
                {
                    "if": {"properties": {"validation_mode": {"const": "static"}}},
                    "then": {"required": ["static_verification"]},
                },
            ],
        }
    },
}


def validate_schema(data: dict) -> tuple[bool, str]:
    """Validate against JSON schema."""
    try:
        from jsonschema import validate
        from jsonschema.exceptions import ValidationError
        validate(instance=data, schema=SCHEMA)
        return True, "Schema validation passed"
    except ImportError:
        return False, "jsonschema package not installed. Run: pip install jsonschema"
    except ValidationError as e:
        return False, f"Schema validation failed: {e.message}"


def validate_mode_rules(data: dict) -> tuple[bool, str]:
    """Enforce validation mode rules to prevent false positives."""
    mode = data.get("validation_mode")
    phase = data.get("phase", 1)
    gates = data.get("gates", [])

    if mode == "functional":
        # Track A: Phase 1 - 8 Quality Gates on AWS g5.xlarge
        if phase != 1:
            return False, f"functional mode requires phase=1, got phase={phase}"

        # All 8 gates must be present
        if len(gates) != 8:
            return False, f"functional mode requires 8 gates, got {len(gates)}"

        # All gates must be validation_mode='functional'
        for gate in gates:
            if gate.get("validation_mode") != "functional":
                return False, f"Gate {gate['gate']}: validation_mode must be 'functional' in functional mode"
            if gate.get("status") != "PASS":
                return False, f"Gate {gate['gate']}: status must be 'PASS' in functional mode"
            if not gate.get("evidence", "").strip():
                return False, f"Gate {gate['gate']}: evidence required for functional PASS"
            if gate.get("status") == "dry_run_validated":
                return False, f"Gate {gate['gate']}: dry_run_validated not allowed in functional mode"

        # Track A enforcement checks must all be functional PASS
        for check_name, check_data in data.get("track_a_enforcement", {}).items():
            if check_data.get("validation_mode") != "functional":
                return False, f"Enforcement {check_name}: validation_mode must be 'functional'"
            if check_data.get("status") != "PASS":
                return False, f"Enforcement {check_name}: status must be 'PASS'"
            if not check_data.get("evidence", "").strip():
                return False, f"Enforcement {check_name}: evidence required for functional PASS"

        # INT8 comparison checks must all be functional PASS
        for check_name, check_data in data.get("int8_comparison", {}).items():
            if check_data.get("validation_mode") != "functional":
                return False, f"INT8 {check_name}: validation_mode must be 'functional'"
            if check_data.get("status") != "PASS":
                return False, f"INT8 {check_name}: status must be 'PASS'"
            if not check_data.get("evidence", "").strip():
                return False, f"INT8 {check_name}: evidence required for functional PASS"

        if not data.get("all_gates_executed"):
            return False, "all_gates_executed must be true in functional mode"
        if not data.get("all_gates_pass"):
            return False, "all_gates_pass must be true in functional mode"

        return True, "Functional mode validation passed: all 8 Track A Quality Gates executed and passed"

    elif mode == "target":
        # Track B: Phase 2 - 5 Critical Gates on Jetson Orin
        if phase != 2:
            return False, f"target mode requires phase=2, got phase={phase}"

        # All 5 gates must be present
        if len(gates) != 5:
            return False, f"target mode requires 5 gates, got {len(gates)}"

        # All gates must be validation_mode='target'
        for gate in gates:
            if gate.get("validation_mode") != "target":
                return False, f"Gate {gate['gate']}: validation_mode must be 'target' in target mode"
            if gate.get("status") != "PASS":
                return False, f"Gate {gate['gate']}: status must be 'PASS' in target mode"
            if not gate.get("evidence", "").strip():
                return False, f"Gate {gate['gate']}: evidence required for target PASS"
            if gate.get("status") == "dry_run_validated":
                return False, f"Gate {gate['gate']}: dry_run_validated not allowed in target mode"

        # Track B critical checks must all be target PASS
        for check_name, check_data in data.get("track_b_critical", {}).items():
            if check_data.get("validation_mode") != "target":
                return False, f"Critical {check_name}: validation_mode must be 'target'"
            if check_data.get("status") != "PASS":
                return False, f"Critical {check_name}: status must be 'PASS'"
            if not check_data.get("evidence", "").strip():
                return False, f"Critical {check_name}: evidence required for target PASS"

        if not data.get("all_gates_executed"):
            return False, "all_gates_executed must be true in target mode"
        if not data.get("all_gates_pass"):
            return False, "all_gates_pass must be true in target mode"

        return True, "Target mode validation passed: all 5 Track B Critical Gates executed and passed"

    elif mode == "dry_run":
        # Dry-run mode: simulation only, MUST NOT pass CI
        # Allow 5 or 8 gates (Track A or B dry-run)
        if len(gates) not in (5, 8):
            return False, f"dry_run mode requires 5 or 8 gates, got {len(gates)}"

        for gate in gates:
            if gate.get("validation_mode") != "dry_run":
                return False, f"Gate {gate['gate']}: validation_mode must be 'dry_run' in dry_run mode"
            if gate.get("status") != "dry_run_validated":
                return False, f"Gate {gate['gate']}: status must be 'dry_run_validated' in dry_run mode"
            if not gate.get("evidence", "").strip():
                return False, f"Gate {gate['gate']}: evidence required for dry_run_validated"

        # Dry-run MUST have all_gates_pass=false and all_gates_executed=false
        if data.get("all_gates_pass"):
            return False, "all_gates_pass MUST be false in dry_run mode (dry-run cannot pass CI)"
        if data.get("all_gates_executed"):
            return False, "all_gates_executed MUST be false in dry_run mode"
        if not data.get("blocker"):
            return False, "blocker required in dry_run mode (must document dry-run limitation)"

        return True, "Dry-run mode validation passed: honest simulation reporting (cannot pass CI)"

    elif mode == "static":
        # Static mode (legacy): config/code verification only
        if data.get("all_gates_pass"):
            return False, "all_gates_pass must be false in static mode"
        if data.get("all_gates_executed"):
            return False, "all_gates_executed must be false in static mode"
        if not data.get("blocker"):
            return False, "blocker required in static mode"
        if not data.get("next_step"):
            return False, "next_step required in static mode"

        # Gates 1-3 should be functional PASS, 4-8 static NOT_EXECUTABLE
        for gate in gates:
            gate_num = gate.get("gate")
            if gate_num in [1, 2, 3]:
                if gate.get("validation_mode") != "functional":
                    return False, f"Gate {gate_num}: should be 'functional' (CPU-runnable)"
                if gate.get("status") != "PASS":
                    return False, f"Gate {gate_num}: should be 'PASS' (verified locally)"
            elif gate_num in [4, 5, 6, 7, 8]:
                if gate.get("validation_mode") != "static":
                    return False, f"Gate {gate_num}: should be 'static' (requires GPU/Docker)"
                if gate.get("status") != "NOT_EXECUTABLE":
                    return False, f"Gate {gate_num}: should be 'NOT_EXECUTABLE' in static mode"

        return True, "Static mode validation passed: honest reporting with blocker documented (legacy)"

    else:
        return False, f"Invalid validation_mode: {mode}. Must be 'functional', 'target', 'dry_run', or 'static'"


def validate_false_positive_prevention(data: dict) -> tuple[bool, str]:
    """Additional false-positive prevention checks."""
    mode = data.get("validation_mode")
    gates = data.get("gates", [])

    # Check 1: No gate with status "dry_run_validated" can have all_gates_pass=true
    for gate in gates:
        if gate.get("status") == "dry_run_validated" and data.get("all_gates_pass"):
            return False, f"Gate {gate['gate']}: dry_run_validated gate found but all_gates_pass=true (false positive!)"

    # Check 2: In functional/target mode, no gate should be NOT_EXECUTABLE
    if mode in ("functional", "target"):
        for gate in gates:
            if gate.get("status") == "NOT_EXECUTABLE":
                return False, f"Gate {gate['gate']}: NOT_EXECUTABLE not allowed in {mode} mode (false positive risk)"

    # Check 3: Evidence must be substantive (not placeholder)
    for gate in gates:
        evidence = gate.get("evidence", "").strip()
        if evidence and evidence.lower().startswith("[dry run]"):
            if mode in ("functional", "target"):
                return False, f"Gate {gate['gate']}: evidence contains '[DRY RUN]' in {mode} mode (false positive!)"

    # Check 4: Duration should be > 0 for actual execution
    if mode in ("functional", "target"):
        for gate in gates:
            if gate.get("status") == "PASS":
                duration = gate.get("duration_seconds", 0)
                if duration <= 0:
                    return False, f"Gate {gate['gate']}: duration_seconds must be > 0 for executed gate"

    return True, "False-positive prevention checks passed"


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: validate_gate_results.py <gate_results.json>", file=sys.stderr)
        return 1

    path = Path(sys.argv[1])
    if not path.exists():
        print(f"File not found: {path}", file=sys.stderr)
        return 1

    with open(path) as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError as e:
            print(f"Invalid JSON: {e}", file=sys.stderr)
            return 1

    # Schema validation
    ok, msg = validate_schema(data)
    if not ok:
        print(f"❌ {msg}", file=sys.stderr)
        return 1
    print(f"✅ {msg}")

    # Mode-specific validation rules
    ok, msg = validate_mode_rules(data)
    if not ok:
        print(f"❌ {msg}", file=sys.stderr)
        return 1
    print(f"✅ {msg}")

    # False-positive prevention
    ok, msg = validate_false_positive_prevention(data)
    if not ok:
        print(f"❌ {msg}", file=sys.stderr)
        return 1
    print(f"✅ {msg}")

    print("\n✅ gate_results.json validation PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())