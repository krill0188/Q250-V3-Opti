# TensorRT Engine Version Validation

## Overview

This document describes the validation process for TensorRT engine version metadata against the project's pinned version manifest. The validation ensures all built engines report versions exactly matching the pinned manifest.

## Pinned Version Manifest

| Component | Pinned Version | Description |
|-----------|----------------|-------------|
| **TensorRT** | `8.6.x` | TensorRT runtime version (major.minor.patch) |
| **cuDNN** | `8.x` | cuDNN library version (major.minor) |
| **CUDA** | `12.x` | CUDA toolkit version (major.minor) |
| **Compute Capability** | `sm_87` (8.7) | GPU compute capability for Jetson Orin |
| **Architecture** | `aarch64` | ARM64 architecture (Jetson Orin) |

## Validation Scripts

### Python Script: `scripts/validation/validate_engine_versions.py`

Standalone Python script for comprehensive engine version validation.

**Usage:**
```bash
# Basic validation
python3 scripts/validation/validate_engine_versions.py --tensorrt-dir tensorrt_models

# Verbose output with binding details
python3 scripts/validation/validate_engine_versions.py --tensorrt-dir tensorrt_models --verbose

# Output results as JSON for CI/CD integration
python3 scripts/validation/validate_engine_versions.py --tensorrt-dir tensorrt_models --output-json validation_results.json

# Strict mode (exit code 1 on any mismatch)
python3 scripts/validation/validate_engine_versions.py --tensorrt-dir tensorrt_models --strict
```

**Options:**
| Option | Description |
|--------|-------------|
| `--tensorrt-dir DIR` | Directory containing `.engine` files (default: `tensorrt_models`) |
| `--output-json FILE` | Write validation results as JSON |
| `--verbose, -v` | Verbose output including engine binding details |
| `--strict` | Exit with non-zero code on any mismatch |

### Shell Wrapper: `scripts/validation/validate_engine_versions.sh`

CI/CD-friendly shell wrapper that follows project conventions.

**Usage:**
```bash
# Basic validation
./scripts/validation/validate_engine_versions.sh --tensorrt-dir tensorrt_models

# With JSON output
./scripts/validation/validate_engine_versions.sh --tensorrt-dir tensorrt_models --output-json validation_results.json

# Verbose mode
./scripts/validation/validate_engine_versions.sh --tensorrt-dir tensorrt_models --verbose
```

## Validation Process

The validation performs the following checks:

### 1. System Version Checks
- TensorRT version matches `8.6.x`
- cuDNN version matches `8.x` (e.g., 8900 = 8.9.0)
- CUDA version matches `12.x`
- GPU compute capability is `8.7` (sm_87)
- System architecture is `aarch64` (ARM64)

### 2. Engine Metadata Extraction
For each `.engine` file in the tensorrt directory:
- File size and SHA256 checksum
- TensorRT version used to build the engine
- Number of layers and bindings
- Binding details (name, shape, dtype, input/output)

### 3. Engine Version Checks
- Each engine's TensorRT version matches pinned `8.6.x`

## CI/CD Integration

### GitHub Actions Integration

The validation is integrated into the GitHub Actions workflow `.github/workflows/tensorrt-arm64-engine-build.yml` under the `verify-engines` job:

```yaml
- name: Verify Version Metadata Matches Pinned Versions
  run: |
    # Runs on Jetson Orin instance via SSH
    python3 -c "
    import tensorrt as trt
    import torch
    # ... version checks against pinned versions
    "
```

### Expected Workflow

1. **Provision** Jetson Orin instance (ARM64, JetPack 6.x)
2. **Health Check** validates TensorRT 8.6.x, cuDNN 8.x, CUDA 12.x, sm_87, aarch64
3. **Build Engines** for binary/multiclass models with FP16, INT8 Entropy, INT8 Percentile
4. **Verify Engines** load/execute on ARM64
5. **Validate Version Metadata** using this validation script
6. **Archive** build logs, engine artifacts, verification logs with SHA256 checksums

## Output Format

### Console Output
```
======================================================================
TENSORRT ENGINE VERSION VALIDATION REPORT
======================================================================

TensorRT Directory: tensorrt_models
Overall Status: PASS ✓

--- System Version Checks ---
  ✓ tensorrt: 8.6.3 ✓
      Pinned: 8.6.x | Actual: 8.6.3
  ✓ cudnn: 8900 ✓
      Pinned: 8.x | Actual: 8900
  ✓ cuda: 12.2 ✓
      Pinned: 12.x | Actual: 12.2
  ✓ compute_capability: 8.7 ✓
      Pinned: 8.7 | Actual: 8.7
  ✓ architecture: aarch64 ✓
      Pinned: aarch64 | Actual: aarch64

--- Engine Metadata ---
  Engine: audio_classifier_binary_fp16.engine
    Size: 12,345,678 bytes (11.77 MB)
    SHA256: a1b2c3d4...
    TensorRT Version: 8.6.3
    Layers: 45
    Bindings: 2

--- Engine Version Checks ---
  ✓ tensorrt_engine_audio_classifier_binary_fp16: 8.6.3 ✓

--- ALL CHECKS PASSED ---
======================================================================
```

### JSON Output
```json
{
  "tensorrt_dir": "tensorrt_models",
  "system_info": {
    "tensorrt": "8.6.3",
    "cudnn": "8900",
    "cuda": "12.2",
    "compute_capability": "8.7",
    "architecture": "aarch64"
  },
  "pinned_versions": {
    "tensorrt": "8.6.x",
    "cudnn": "8.x",
    "cuda": "12.x",
    "compute_capability": "8.7",
    "architecture": "aarch64"
  },
  "engine_metadata": [
    {
      "engine_file": "audio_classifier_binary_fp16.engine",
      "path": "tensorrt_models/audio_classifier_binary_fp16.engine",
      "size_bytes": 12345678,
      "sha256": "a1b2c3d4...",
      "tensorrt_version": "8.6.3",
      "num_layers": 45,
      "num_bindings": 2,
      "bindings": [...],
      "error": null
    }
  ],
  "version_checks": {
    "tensorrt": {"pinned": "8.6.x", "actual": "8.6.3", "passed": true, "message": "tensorrt: 8.6.3 ✓"},
    "cudnn": {"pinned": "8.x", "actual": "8900", "passed": true, "message": "cudnn: 8900 ✓"},
    "cuda": {"pinned": "12.x", "actual": "12.2", "passed": true, "message": "cuda: 12.2 ✓"},
    "compute_capability": {"pinned": "8.7", "actual": "8.7", "passed": true, "message": "compute_capability: 8.7 ✓"},
    "architecture": {"pinned": "aarch64", "actual": "aarch64", "passed": true, "message": "architecture: aarch64 ✓"},
    "tensorrt_engine_audio_classifier_binary_fp16": {"pinned": "8.6.x", "actual": "8.6.3", "passed": true, "message": "tensorrt (engine): 8.6.3 ✓"}
  },
  "overall_pass": true,
  "mismatches": []
}
```

## Mismatch Handling

If any mismatch is detected:

1. **System-level mismatch**: Indicates the Jetson Orin instance doesn't meet requirements
   - Re-provision with correct JetPack/TensorRT version
   - Check CloudJetson instance type and region

2. **Engine-level mismatch**: Indicates engine was built with wrong TensorRT version
   - Rebuild engines on correct Jetson Orin instance
   - Verify `export_tensorrt.py` uses correct TensorRT installation

3. **Missing engines**: No `.engine` files found
   - Check build stage completed successfully
   - Verify `tensorrt_models` directory path

## Related Files

- `scripts/validation/validate_engine_versions.py` - Main validation script
- `scripts/validation/validate_engine_versions.sh` - CI/CD shell wrapper
- `.github/workflows/tensorrt-arm64-engine-build.yml` - GitHub Actions workflow
- `scripts/ci/check_tensorrt_version.sh` - CI helper for TensorRT version pin
- `scripts/jetson_health_check.sh` - Jetson hardware/software validation
