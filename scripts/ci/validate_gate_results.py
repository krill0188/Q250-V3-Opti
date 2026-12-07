#!/usr/bin/env python3
"""Validate gate_results.json against Track A schema with functional mode enforcement.

This script is run in CI summary job to prevent false positives:
- In 'functional' mode: all 8 gates MUST have validation_mode='functional' and status='PASS' with evidence
- In 'static' mode: all_gates_pass MUST be false, all_gates_executed MUST be false, blocker required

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
        "all_gates_executed",
        "all_gates_pass",
        "target",
        "cuda_arch",
        "gates",
        "track_a_enforcement",
        "int8_comparison",
        "blocker",
        "next_step",
    ],
    "properties": {
        "phase": {"const": 1},
        "schema_version": {"type": "string", "pattern": "^\\d+\\.\\d+\\.\\d+$"},
        "validation_mode": {"enum": ["functional", "static"]},
        "generated_at": {"type": "string", "format": "date-time"},
        "all_gates_pass": {"type": "boolean"},
        "all_gates_executed": {"type": "boolean"},
        "gates": {
            "type": "array",
            "minItems": 8,
            "maxItems": 8,
            "items": {
                "type": "object",
                "required": ["gate", "name", "status", "validation_mode", "execution_host"],
                "properties": {
                    "gate": {"type": "integer", "minimum": 1, "maximum": 8},
                    "name": {"type": "string"},
                    "status": {"enum": ["PASS", "FAIL", "NOT_EXECUTABLE"]},
                    "validation_mode": {"enum": ["functional", "static"]},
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
        "int8_comparison": {
            "type": "object",
            "required": [
                "entropy_calibration",
                "percentile_99_9_calibration",
                "calibration_cache_roundtrip",
            ],
            "properties": {
                "entropy_calibration": {"$ref": "#/$defs/enforcement_check"},
                "percentile_99_9_calibration": {"$ref": "#/$defs/enforcement_check"},
                "calibration_cache_roundtrip": {"$ref": "#/$defs/enforcement_check"},
            },
        },
        "blocker": {"type": ["string", "null"]},
        "next_step": {"type": "string"},
    },
    "$defs": {
        "enforcement_check": {
            "type": "object",
            "required": ["status", "validation_mode"],
            "properties": {
                "status": {"enum": ["PASS", "FAIL", "NOT_EXECUTABLE", "CONFIG_VERIFIED_NOT_EXECUTED"]},
                "validation_mode": {"enum": ["functional", "static"]},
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


def validate_functional_mode(data: dict) -> tuple[bool, str]:
    """Enforce functional mode rules to prevent false positives."""
    mode = data.get("validation_mode")

    if mode == "functional":
        # All gates must be functional PASS
        for gate in data.get("gates", []):
            if gate.get("validation_mode") != "functional":
                return False, f"Gate {gate['gate']}: validation_mode must be 'functional' in functional mode"
            if gate.get("status") != "PASS":
                return False, f"Gate {gate['gate']}: status must be 'PASS' in functional mode"
            if not gate.get("evidence", "").strip():
                return False, f"Gate {gate['gate']}: evidence required for functional PASS"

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

        return True, "Functional mode validation passed: all gates executed and passed"

    elif mode == "static":
        # Static mode: all_gates_pass MUST be false
        if data.get("all_gates_pass"):
            return False, "all_gates_pass must be false in static mode"
        if data.get("all_gates_executed"):
            return False, "all_gates_executed must be false in static mode"
        if not data.get("blocker"):
            return False, "blocker required in static mode"
        if not data.get("next_step"):
            return False, "next_step required in static mode"

        # Gates 1-3 should be functional PASS, 4-8 static NOT_EXECUTABLE
        for gate in data.get("gates", []):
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

        return True, "Static mode validation passed: honest reporting with blocker documented"

    else:
        return False, f"Invalid validation_mode: {mode}. Must be 'functional' or 'static'"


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

    # Functional mode enforcement
    ok, msg = validate_functional_mode(data)
    if not ok:
        print(f"❌ {msg}", file=sys.stderr)
        return 1
    print(f"✅ {msg}")

    print("\n✅ gate_results.json validation PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())