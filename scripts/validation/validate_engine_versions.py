#!/usr/bin/env python3
"""
Validate TensorRT Engine Version Metadata Against Pinned Versions

This script extracts version metadata from each built TensorRT engine and compares
against the project's pinned TensorRT and cuDNN version manifest.

Pinned Versions (from project manifest):
- TensorRT: 8.6.x
- cuDNN: 8.x (JetPack 6.x default)
- CUDA: 12.x
- Compute Capability: sm_87 (8.7)
- Architecture: aarch64 (ARM64)

Usage:
    python3 validate_engine_versions.py [--tensorrt-dir PATH] [--output-json PATH]
"""

import argparse
import json
import os
import platform
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Pinned version manifest
PINNED_VERSIONS = {
    "tensorrt": "8.6.x",
    "cudnn": "8.x",
    "cuda": "12.x",
    "compute_capability": "8.7",  # sm_87
    "architecture": "aarch64",
}

# Acceptable version ranges (for flexible matching)
VERSION_RANGES = {
    "tensorrt": {"major": 8, "minor": 6},  # 8.6.x
    "cudnn": {"major": 8},  # 8.x
    "cuda": {"major": 12},  # 12.x
    "compute_capability": {"major": 8, "minor": 7},  # 8.7
}


def get_system_info() -> Dict[str, str]:
    """Collect system version information."""
    info = {}

    # TensorRT version
    try:
        import tensorrt as trt
        info["tensorrt"] = trt.__version__
    except ImportError:
        info["tensorrt"] = "NOT_INSTALLED"

    # cuDNN version
    try:
        import torch
        cudnn_ver = torch.backends.cudnn.version()
        if cudnn_ver is not None:
            info["cudnn"] = str(cudnn_ver)
        else:
            info["cudnn"] = "NOT_AVAILABLE"
    except (ImportError, AttributeError):
        info["cudnn"] = "NOT_AVAILABLE"

    # CUDA version
    try:
        result = subprocess.run(
            ["nvcc", "--version"],
            capture_output=True,
            text=True,
            timeout=5
        )
        for line in result.stdout.split('\n'):
            if "release" in line:
                info["cuda"] = line.split("release")[1].split(",")[0].strip()
                break
        else:
            info["cuda"] = "UNKNOWN"
    except (subprocess.SubprocessError, FileNotFoundError):
        info["cuda"] = "NOT_AVAILABLE"

    # Compute capability
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=compute_cap", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=5
        )
        info["compute_capability"] = result.stdout.strip()
    except (subprocess.SubprocessError, FileNotFoundError):
        info["compute_capability"] = "UNKNOWN"

    # Architecture
    info["architecture"] = platform.machine()

    return info


def check_version_match(actual: str, pinned: str, component: str) -> Tuple[bool, str]:
    """Check if actual version matches pinned version requirement."""
    if actual in ("NOT_INSTALLED", "NOT_AVAILABLE", "UNKNOWN"):
        return False, f"{component}: {actual}"

    # Handle architecture separately (not a version string)
    if component == "architecture":
        if actual == "aarch64":
            return True, f"{component}: {actual} ✓"
        return False, f"{component}: {actual} ✗ (expected aarch64)"

    # Parse version strings for other components
    try:
        actual_parts = [int(x) for x in actual.split('.')[:3]]
    except ValueError:
        return False, f"{component}: {actual} (unparsable)"

    range_spec = VERSION_RANGES.get(component, {})

    if component == "tensorrt":
        # Must be 8.6.x
        if len(actual_parts) >= 2 and actual_parts[0] == 8 and actual_parts[1] == 6:
            return True, f"{component}: {actual} ✓"
        return False, f"{component}: {actual} ✗ (expected 8.6.x)"

    elif component == "cudnn":
        # Must be 8.x (cuDNN version is a single integer like 8900 for 8.9.0)
        try:
            cudnn_ver = int(actual)
            major = cudnn_ver // 1000
            if major == 8:
                return True, f"{component}: {actual} ✓"
        except ValueError:
            pass
        return False, f"{component}: {actual} ✗ (expected 8.x)"

    elif component == "cuda":
        # Must be 12.x
        if len(actual_parts) >= 1 and actual_parts[0] == 12:
            return True, f"{component}: {actual} ✓"
        return False, f"{component}: {actual} ✗ (expected 12.x)"

    elif component == "compute_capability":
        # Must be 8.7 (sm_87)
        if actual == "8.7" or actual.startswith("8.7"):
            return True, f"{component}: {actual} ✓"
        return False, f"{component}: {actual} ✗ (expected 8.7)"

    return False, f"{component}: {actual} (no validation rule)"


def extract_engine_metadata(engine_path: Path) -> Dict:
    """Extract metadata from a TensorRT engine file."""
    metadata = {
        "engine_file": engine_path.name,
        "path": str(engine_path),
        "size_bytes": engine_path.stat().st_size,
        "sha256": "",
        "tensorrt_version": "",
        "num_layers": 0,
        "num_bindings": 0,
        "bindings": [],
        "error": None,
    }

    # Compute SHA256
    import hashlib
    sha256_hash = hashlib.sha256()
    with open(engine_path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            sha256_hash.update(chunk)
    metadata["sha256"] = sha256_hash.hexdigest()

    # Extract engine metadata using TensorRT
    try:
        import tensorrt as trt
        metadata["tensorrt_version"] = trt.__version__

        logger = trt.Logger(trt.Logger.WARNING)
        runtime = trt.Runtime(logger)

        with open(engine_path, "rb") as f:
            engine_data = f.read()

        engine = runtime.deserialize_cuda_engine(engine_data)

        if engine is None:
            metadata["error"] = "Failed to deserialize engine"
            return metadata

        metadata["num_layers"] = engine.num_layers
        metadata["num_bindings"] = engine.num_bindings

        for i in range(engine.num_bindings):
            name = engine.get_binding_name(i)
            shape = engine.get_binding_shape(i)
            dtype = str(engine.get_binding_dtype(i))
            is_input = engine.binding_is_input(i)
            metadata["bindings"].append({
                "index": i,
                "name": name,
                "shape": list(shape) if shape else [],
                "dtype": dtype,
                "is_input": is_input,
            })

    except Exception as e:
        metadata["error"] = str(e)

    return metadata


def validate_engines(tensorrt_dir: Path) -> Dict:
    """Validate all engines in the tensorrt directory."""
    results = {
        "tensorrt_dir": str(tensorrt_dir),
        "system_info": get_system_info(),
        "pinned_versions": PINNED_VERSIONS,
        "engine_metadata": [],
        "version_checks": {},
        "overall_pass": True,
        "mismatches": [],
    }

    # Check system versions against pinned versions
    sys_info = results["system_info"]
    for component, actual in sys_info.items():
        passed, msg = check_version_match(actual, PINNED_VERSIONS.get(component, ""), component)
        results["version_checks"][component] = {
            "pinned": PINNED_VERSIONS.get(component, "N/A"),
            "actual": actual,
            "passed": passed,
            "message": msg,
        }
        if not passed:
            results["overall_pass"] = False
            results["mismatches"].append(msg)

    # Find and validate engine files
    engine_files = list(tensorrt_dir.glob("*.engine"))
    if not engine_files:
        results["mismatches"].append("No .engine files found in tensorrt directory")
        results["overall_pass"] = False
    else:
        print(f"Found {len(engine_files)} engine file(s)")

    for engine_file in engine_files:
        print(f"Validating: {engine_file.name}")
        meta = extract_engine_metadata(engine_file)
        results["engine_metadata"].append(meta)

        # Check if engine's TensorRT version matches pinned version
        if meta["tensorrt_version"]:
            engine_trt = meta["tensorrt_version"]
            passed, msg = check_version_match(engine_trt, PINNED_VERSIONS["tensorrt"], "tensorrt (engine)")
            check_key = f"tensorrt_engine_{engine_file.stem}"
            results["version_checks"][check_key] = {
                "pinned": PINNED_VERSIONS["tensorrt"],
                "actual": engine_trt,
                "passed": passed,
                "message": msg,
            }
            if not passed:
                results["overall_pass"] = False
                results["mismatches"].append(f"Engine {engine_file.name}: {msg}")

        if meta["error"]:
            results["overall_pass"] = False
            results["mismatches"].append(f"Engine {engine_file.name}: {meta['error']}")

    return results


def print_results(results: Dict, verbose: bool = False):
    """Print validation results in a readable format."""
    print("\n" + "=" * 70)
    print("TENSORRT ENGINE VERSION VALIDATION REPORT")
    print("=" * 70)

    print(f"\nTensorRT Directory: {results['tensorrt_dir']}")
    print(f"Overall Status: {'PASS ✓' if results['overall_pass'] else 'FAIL ✗'}")

    print("\n--- System Version Checks ---")
    for component, check in results["version_checks"].items():
        if component in ("tensorrt", "cudnn", "cuda", "compute_capability", "architecture"):
            status = "✓" if check["passed"] else "✗"
            print(f"  {status} {check['message']}")
            print(f"      Pinned: {check['pinned']} | Actual: {check['actual']}")

    print("\n--- Engine Metadata ---")
    for meta in results["engine_metadata"]:
        print(f"\n  Engine: {meta['engine_file']}")
        print(f"    Size: {meta['size_bytes']:,} bytes ({meta['size_bytes']/1024/1024:.2f} MB)")
        print(f"    SHA256: {meta['sha256'][:16]}...")
        print(f"    TensorRT Version: {meta['tensorrt_version'] or 'N/A'}")
        print(f"    Layers: {meta['num_layers']}")
        print(f"    Bindings: {meta['num_bindings']}")
        if meta["error"]:
            print(f"    ERROR: {meta['error']}")
        if verbose:
            for binding in meta["bindings"]:
                io = "input" if binding["is_input"] else "output"
                print(f"      Binding {binding['index']} ({io}): {binding['name']} shape={binding['shape']} dtype={binding['dtype']}")

    print("\n--- Engine Version Checks ---")
    for component, check in results["version_checks"].items():
        if component.startswith("tensorrt_engine_"):
            status = "✓" if check["passed"] else "✗"
            print(f"  {status} {check['message']}")

    if results["mismatches"]:
        print("\n--- MISMATCHES DETECTED ---")
        for mismatch in results["mismatches"]:
            print(f"  ✗ {mismatch}")
    else:
        print("\n--- ALL CHECKS PASSED ---")

    print("\n" + "=" * 70)


def main():
    parser = argparse.ArgumentParser(
        description="Validate TensorRT engine version metadata against pinned versions"
    )
    parser.add_argument(
        "--tensorrt-dir",
        type=Path,
        default=Path("tensorrt_models"),
        help="Directory containing TensorRT engine files (default: tensorrt_models)"
    )
    parser.add_argument(
        "--output-json",
        type=Path,
        help="Output validation results as JSON"
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Verbose output including engine binding details"
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with non-zero code on any mismatch"
    )

    args = parser.parse_args()

    if not args.tensorrt_dir.exists():
        print(f"ERROR: TensorRT directory not found: {args.tensorrt_dir}")
        sys.exit(1)

    print(f"Validating engines in: {args.tensorrt_dir}")
    results = validate_engines(args.tensorrt_dir)

    print_results(results, verbose=args.verbose)

    if args.output_json:
        with open(args.output_json, "w") as f:
            json.dump(results, f, indent=2)
        print(f"\nResults written to: {args.output_json}")

    if args.strict and not results["overall_pass"]:
        sys.exit(1)
    elif not results["overall_pass"]:
        sys.exit(1)
    else:
        sys.exit(0)


if __name__ == "__main__":
    main()
