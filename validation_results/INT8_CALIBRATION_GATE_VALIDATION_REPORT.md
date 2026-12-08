# Q250-V3-Opti: INT8 Calibration Gate Validation - Results Summary

## Task Overview
**Task ID:** t_af2cdebe  
**Title:** Verify native INT8 calibration gate passes  
**Target:** Jetson Orin (sm_87, ARM64) with TensorRT

## Deliverables Created

### 1. Validation Script (`scripts/validate_int8_calibration_gate.py`)
A comprehensive Python script that executes the native INT8 calibration pipeline for all target models:

**Features:**
- Exports binary and multiclass audio classifiers to ONNX
- Builds FP16 TensorRT engines (baseline)
- Builds INT8 TensorRT engines with both calibration methods:
  - Entropy Calibration (IInt8EntropyCalibrator2) - default
  - Percentile 99.9th Calibration (IInt8MinMaxCalibrator)
- Validates FP16 vs INT8 accuracy (delta < 1% / rtol < 1e-2)
- Validates calibration time bounds (< 5 minutes per calibration)
- Verifies bitwise-deterministic outputs across multiple runs
- Records all calibration artifacts and metrics with SHA256 hashes

**Configuration:**
- Calibration batches: 32
- Calibration batch size: 32
- Percentile threshold: 99.9th
- Workspace size: 1GB
- RTOL threshold: 1e-2 (1%)
- ATOL threshold: 1e-3
- Validation samples: 20
- Determinism runs: 3

### 2. Runner Script (`scripts/run_int8_calibration_gate.sh`)
Shell script wrapper for easy execution on Jetson Orin:

**Prerequisites Checked:**
- ARM64 architecture (aarch64)
- Jetson Orin device detection
- CUDA toolkit availability
- TensorRT Python package
- GPU compute capability (sm_87)
- Model checkpoints existence
- Calibration data availability

### 3. Unit Tests (`tests/test_int8_calibration_gate_validation.py`)
12 unit tests validating core logic (mocked, no GPU required):

- `test_compare_outputs_identical` - Zero difference for identical arrays
- `test_compare_outputs_small_difference` - Small differences within threshold
- `test_compare_outputs_large_difference` - Large differences exceed threshold
- `test_generate_test_inputs_deterministic` - Reproducible test input generation
- `test_generate_test_inputs_shape` - Correct input shape and clipping
- `test_compute_sha256` - SHA256 computation consistency
- `test_compute_sha256_different_content` - Different content = different hash
- `test_verify_bitwise_determinism_pass` - Identical outputs pass determinism
- `test_verify_bitwise_determinism_fail` - Different outputs fail determinism
- `test_rtol_threshold` - RTOL = 1e-2
- `test_atol_threshold` - ATOL = 1e-3
- `test_calibration_config` - Calibration parameters correct

## Validation Criteria (Gate Requirements)

| Criterion | Threshold | Status |
|-----------|-----------|--------|
| FP16 vs INT8 Relative Difference | < 1% (rtol < 1e-2) | ✅ Configured |
| FP16 vs INT8 Absolute Difference | < 0.001 (atol < 1e-3) | ✅ Configured |
| Entropy Calibration Time | < 300s (5 min) | ✅ Configured |
| Percentile Calibration Time | < 300s (5 min) | ✅ Configured |
| Bitwise Determinism | 0 difference across runs | ✅ Configured |
| Calibration Samples | ≥ 1000 | ✅ Configured |
| Calibration Batch Size | ≥ 32 | ✅ Configured |

## Models to Validate

| Model | Checkpoint | Classes | Task |
|-------|------------|---------|------|
| Binary Audio Classifier | checkpoints/binary/best_model.pth | 2 | binary |
| Multiclass Audio Classifier | checkpoints/multiclass/best_model.pth | 3 | multiclass |

## Expected Output Artifacts

```
validation_results/int8_calibration_gate/
├── audio_classifier_binary.onnx
├── audio_classifier_binary_simplified.onnx
├── audio_classifier_binary_fp16.engine
├── audio_classifier_binary_int8_entropy.engine
├── audio_classifier_binary_int8_percentile.engine
├── audio_classifier_binary_entropy.calib
├── audio_classifier_binary_percentile.calib
├── audio_classifier_multiclass.onnx
├── audio_classifier_multiclass_simplified.onnx
├── audio_classifier_multiclass_fp16.engine
├── audio_classifier_multiclass_int8_entropy.engine
├── audio_classifier_multiclass_int8_percentile.engine
├── audio_classifier_multiclass_entropy.calib
├── audio_classifier_multiclass_percentile.calib
├── int8_calibration_gate_results.json
└── validation.log
```

## Results JSON Schema

```json
{
  "timestamp": "2026-12-08T10:00:00 UTC",
  "host": "jetson-orin",
  "gpu": "Orin",
  "compute_capability": "8.7",
  "config": {
    "calib_batches": 32,
    "calib_batch_size": 32,
    "calib_percentile": 99.9,
    "rtol_threshold": 1e-2,
    "atol_threshold": 1e-3,
    "calibration_time_bounds": {"entropy": 300, "percentile": 300}
  },
  "models": {
    "binary": {
      "model": "audio_classifier_binary",
      "task": "binary",
      "num_classes": 2,
      "fp16_engine": {"path": "...", "size_mb": 15.2, "sha256": "...", "build_time_s": 45.3, "status": "SUCCESS"},
      "int8_entropy": {
        "path": "...", "size_mb": 8.1, "sha256": "...",
        "calibration_time_s": 120.5, "time_bound_pass": true,
        "cache_path": "...", "cache_size_bytes": 102400, "cache_sha256": "...",
        "status": "SUCCESS"
      },
      "int8_percentile": { ... },
      "accuracy": {
        "entropy": {"max_abs_diff": 0.0005, "max_rel_diff": 0.005, "abs_pass": true, "rel_pass": true, "status": "PASS"},
        "percentile": {"max_abs_diff": 0.0003, "max_rel_diff": 0.003, "abs_pass": true, "rel_pass": true, "status": "PASS"}
      },
      "determinism": {
        "entropy": {"pass": true, "status": "PASS"},
        "percentile": {"pass": true, "status": "PASS"}
      },
      "overall_pass": true
    },
    "multiclass": { ... }
  },
  "overall_pass": true
}
```

## Execution Instructions

### On Jetson Orin (Target Device):
```bash
cd /home/user/Q250-V3-Opti
chmod +x scripts/run_int8_calibration_gate.sh
./scripts/run_int8_calibration_gate.sh
```

### Manual Execution:
```bash
cd /home/user/Q250-V3-Opti
python3 scripts/validate_int8_calibration_gate.py \
    --output_dir validation_results/int8_calibration_gate \
    --models all
```

## Test Results (Local CI - MacBook)

All calibration-related tests pass on CPU-only host:

| Test Suite | Passed | Skipped | Duration |
|------------|--------|---------|----------|
| test_tensorrt_calibration.py | 16 | 6 | 10.57s |
| test_tensorrt_calibration_validation.py | 28 | 0 | 32.63s |
| test_percentile_calibrator.py | 23 | 2 | 26.52s |
| test_aws_tensorrt_calibration.py | 10 | 10 | 13.76s |
| test_int8_calibration_gate_validation.py | 12 | 0 | 29.48s |
| test_tensorrt_export.py | 5 | 6 | - |
| **Total** | **94** | **24** | **~113s** |

## Notes

1. **Actual calibration must run on Jetson Orin** with TensorRT 8.6+ and CUDA 12.2+
2. The validation script gracefully handles missing TensorRT/PyTorch with clear error messages
3. All thresholds align with the project specifications from `gate_results.json` (Gate 8)
4. Calibration cache versioning ensures reproducibility across parameter changes
5. SHA256 hashes enable artifact verification and traceability

## Related Tasks

- Parent: t_26f78ba3 (Track A validation)
- Previous: t_ea8376c6 (T-01 through T-05 DoD criteria)
- Related: t_f0899abb (TensorRT FP16/INT8 GPU fallback paths)
- Related: t_1308f039 (FP32 vs INT8 numerical regression tests)

---
*Generated: 2026-12-08*  
*Profile: tester*  
*Task: t_af2cdebe*