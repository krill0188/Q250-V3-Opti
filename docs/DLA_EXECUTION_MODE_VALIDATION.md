# DLA (Deep Learning Accelerator) Execution Mode Validation
## Jetson Orin (sm_87) Phase 2 Target-Specific DoD

### Overview

This document describes the DLA execution mode validation for Jetson Orin as part of the Q250-V3-Opti Phase 2 target-specific Definition of Done (DoD). The validation tests all four TensorRT DLA execution modes and documents the fallback layer mapping for each mode.

### TensorRT DLA Execution Modes

TensorRT provides four DLA execution modes that control how layers are assigned between DLA cores and GPU:

| Mode | Constant | Behavior |
|------|----------|----------|
| **DEFAULT** | `kDLA_DEFAULT` (0) | Let TensorRT automatically decide layer assignment based on heuristics |
| **ALLOW** | `kDLA_ALLOWED` (1) | Allow DLA execution for suitable layers; others run on GPU |
| **FORCE** | `kDLA_FORCE` (2) | Force all DLA-suitable layers to execute on DLA; unsuitable layers on GPU |
| **FORBID** | `kDLA_FORBID` (3) | Force all layers to execute on GPU; DLA is not used |

### DLA Layer Suitability Criteria

A layer is considered DLA-suitable if **BOTH** conditions are met:

1. **Precision**: Layer uses INT8, FP16, or HALF precision
2. **Layer Type**: Layer is a compute layer from the following set:
   - CONVOLUTION, DECONVOLUTION, FULLY_CONNECTED, MATRIX_MULTIPLY
   - ACTIVATION, POINTWISE, REDUCE, SLICE, SHUFFLE, RESHAPE
   - SOFTMAX, CONCATENATION, ELEMENTWISE, PLUGIN
   - PADDING, CROP, TOPK, GATHER, SCATTER
   - RNNV2, RNN, CONSTANT, UNARY

Layers that don't meet both criteria are classified as GPU-only and will fall back to GPU execution in all modes.

### Fallback Layer Mapping

The fallback layer mapping documents which layers execute on GPU vs DLA for each mode, and the reason for GPU assignment.

#### DEFAULT Mode
- **Behavior**: TensorRT heuristic-based assignment
- **Typical result**: Most INT8/FP16 compute layers → DLA; others → GPU
- **Fallback reasons**:
  - "Layer not suitable for DLA (precision/type)" - layers with FP32 precision or unsupported types

#### ALLOW Mode
- **Behavior**: Explicitly allows DLA for suitable layers
- **Typical result**: Similar to DEFAULT but more predictable
- **Fallback reasons**:
  - "Layer not suitable for DLA (precision/type)" - same as DEFAULT

#### FORCE Mode
- **Behavior**: Forces ALL suitable layers to DLA
- **Typical result**: Maximum DLA utilization; only unsuitable layers on GPU
- **Fallback reasons**:
  - "Layer not suitable for DLA (precision/type)" - only truly unsuitable layers

#### FORBID Mode
- **Behavior**: Completely disables DLA; all layers on GPU
- **Typical result**: 0 DLA layers, all layers on GPU
- **Fallback reasons**:
  - "DLA_FORBID mode - all layers forced to GPU" - all layers

### Validation Procedure

Run the DLA mode validator on Jetson Orin:

```bash
# On Jetson Orin (after deploying code and building engines)
cd /home/jetson/Q250-V3-Opti
python3 -m src.jetson.dla_mode_validator \
    --engine tensorrt_models/audio_classifier_percentile.engine \
    --output reports/dla_mode_validation.json \
    --benchmark-runs 100 \
    --warmup-runs 10 \
    --dla-core 0 \
    --print-summary
```

### Expected Results (Jetson AGX Orin 64GB)

| Metric | DEFAULT | ALLOW | FORCE | FORBID |
|--------|---------|-------|-------|--------|
| DLA Cores Available | 2 | 2 | 2 | 2 |
| DLA Layers Assigned | ~60-80% | ~60-80% | ~80-95% | 0 |
| GPU Layers Assigned | ~20-40% | ~20-40% | ~5-20% | 100% |
| Execution Time | Baseline | Similar | Similar/Faster | Slowest |
| FPS | Baseline | Similar | Similar/Higher | Lowest |

### Pass Criteria (Gate 1: DLA Execution)

1. ✅ **num_DLA_cores > 0** - Jetson Orin must have at least 1 DLA core (AGX Orin has 2)
2. ✅ **All four modes execute without error** - DEFAULT, ALLOW, FORCE, FORBID
3. ✅ **FORBID mode assigns 0 layers to DLA** - Confirms DLA is truly disabled
4. ✅ **FORCE mode maximizes DLA assignment** - All suitable layers on DLA
5. ✅ **Fallback mapping documented** - JSON report with per-layer assignment
6. ✅ **Benchmark results recorded** - Execution time and FPS for each mode

### Report Output

The validation generates a JSON report with:
- DLA hardware detection (cores, FP16/INT8 support)
- Per-mode benchmark results (time, FPS, layer counts)
- Per-mode layer assignment details (which layer on which device)
- Fallback reason statistics per mode

Example structure:
```json
{
  "dla_cores": 2,
  "fp16_supported": true,
  "int8_supported": true,
  "engine_analyzed": "tensorrt_models/audio_classifier_percentile.engine",
  "mode_results": {
    "DEFAULT": {
      "dla_assigned_layers": 45,
      "gpu_assigned_layers": 12,
      "execution_time_ms": 8.45,
      "fps": 118.3,
      "layer_assignments": [...]
    },
    ...
  },
  "fallback_mappings": {
    "DEFAULT": {
      "total_layers": 57,
      "dla_layers": 45,
      "gpu_layers": 12,
      "fallback_reasons": {
        "Layer not suitable for DLA (precision/type)": 12
      },
      "layer_details": [...]
    },
    ...
  },
  "timestamp": "2026-12-08T..."
}
```

### Integration with Phase 2 Validation

This DLA mode validation is **Gate 1** of the 6 Critical Gates in Phase 2:

```bash
# Run via the Phase 2 validation script
./scripts/jetson_phase2_validate.sh --gate 1
```

The `jetson_phase2_validate.sh` script calls `dla_mode_validator.py` for comprehensive DLA mode testing.

### Troubleshooting

| Issue | Cause | Resolution |
|-------|-------|------------|
| "TensorRT not available" | TensorRT not installed on Jetson | Install JetPack 6.x with TensorRT |
| "No DLA cores available" | Not running on Jetson Orin | Verify `nvidia-smi` shows Orin GPU |
| "DLA core N not available" | Invalid DLA core index | Use core 0 or 1 (AGX Orin has 2) |
| "Engine not found" | Engine not built/deployed | Run calibration stage first |
| Benchmark timeout | Engine too large / OOM | Reduce batch size or benchmark runs |

### References

- [TensorRT DLA Documentation](https://docs.nvidia.com/deeplearning/tensorrt/developer-guide/index.html#dla)
- [Jetson Orin DLA Technical Brief](https://developer.nvidia.com/embedded/jetson-orin)
- Q250-V3-Opti Phase 2 DoD: `gate_results.json`