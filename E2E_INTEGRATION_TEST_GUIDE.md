# Q250-V3-Opti End-to-End Integration Test: Full Pipeline on Device

## Overview

This document describes the end-to-end integration test suite for the Q250-V3-Opti drone audio classification pipeline running on Jetson Orin (sm_87) hardware.

## Pipeline Architecture

```
Audio Input (16kHz) → Preprocessing (MFCC: 157×40) → TensorRT INT8 Inference (DLA/GPU) → Postprocessing (Softmax) → JSON Output
```

### Components

| Component | Technology | Hardware Target |
|-----------|------------|-----------------|
| Preprocessing | Python (librosa, numpy) | CPU |
| Inference | TensorRT 8.x (INT8) | GPU (SM 87) / DLA |
| Postprocessing | Python (numpy) | CPU |
| Memory Check | Valgrind (LSAN) | CPU/GPU |

## Test Requirements

### Acceptance Criteria

| Criterion | Threshold | Validation Method |
|-----------|-----------|-------------------|
| Frames Processed | 10,000 | Counter in test |
| Frame Drop Rate | < 0.1% | `(dropped / total) < 0.001` |
| Output Schema | JSON Schema | `jsonschema` validation |
| Memory Leaks | Zero | `valgrind --leak-check=full` |

### Hardware Requirements

- **Jetson AGX Orin 64GB** (sm_87 architecture)
- **JetPack 6.x** with TensorRT 8.x
- **CUDA 12.x** with DLA support
- **Valgrind** (for memory leak detection)

## Test Suite Structure

### 1. Local Development Tests (`TestE2EIntegrationLocal`)
- Run on any platform with Python
- Uses Python fallback for inference
- Validates schema and basic pipeline logic

```bash
pytest tests/test_e2e_integration.py::TestE2EIntegrationLocal -v
```

### 2. Jetson Orin Target Tests (`TestE2EIntegrationJetson`)
- Require Jetson Orin hardware (`Q250_JETSON_ORIN=1`)
- Test TensorRT engine loading, DLA execution
- Full 10k frame pipeline validation

```bash
export Q250_JETSON_ORIN=1
pytest tests/test_e2e_integration.py::TestE2EIntegrationJetson -v -m requires_jetson_orin
```

### 3. Performance Benchmarks (`TestPerformanceBenchmarks`)
- Latency benchmark (1000 iterations)
- Throughput benchmark (10 seconds sustained)
- Target: < 10ms mean latency, > 50 FPS

```bash
export Q250_JETSON_ORIN=1
pytest tests/test_e2e_integration.py::TestPerformanceBenchmarks -v -m requires_jetson_orin
```

### 4. Memory Leak Tests (`TestMemoryLeaksValgrind`)
- Require Linux + Valgrind
- CUDA kernel memory leak detection (1000 iterations each)
- TensorRT inference memory leak detection (1000 iterations)

```bash
pytest tests/test_e2e_integration.py::TestMemoryLeaksValgrind -v -m requires_valgrind
```

## Running on Jetson Orin

### Automated Runner Script

```bash
# Full test (10k frames)
./scripts/run_e2e_integration.sh

# Quick test (1k frames)
./scripts/run_e2e_integration.sh --quick

# With DLA acceleration
./scripts/run_e2e_integration.sh --dla

# With memory leak detection
./scripts/run_e2e_integration.sh --valgrind

# Combined
./scripts/run_e2e_integration.sh --quick --dla --valgrind
```

### Manual Steps

1. **Provision Jetson Orin** (via CloudJetson or local hardware)
2. **Deploy codebase** to Jetson
3. **Build CUDA kernels**:
   ```bash
   ./build_cuda.sh Release
   ```
4. **Build with ASAN/LSAN** (for valgrind):
   ```bash
   mkdir -p build_asan && cd build_asan
   cmake -DCMAKE_BUILD_TYPE=Debug \
         -DCMAKE_CUDA_FLAGS="-fsanitize=address,leak" \
         -DCMAKE_CXX_FLAGS="-fsanitize=address,leak" \
         -DCMAKE_SHARED_LINKER_FLAGS="-fsanitize=address,leak" \
         ..
   make -j$(nproc)
   ```
5. **Run TensorRT calibration**:
   ```bash
   ./scripts/jetson_pipeline.sh --stage calibrate
   ```
6. **Run E2E tests**:
   ```bash
   ./scripts/run_e2e_integration.sh [--dla] [--valgrind]
   ```

## Output Schema

The pipeline produces JSON output conforming to this schema:

```json
{
  "frame_id": 0,
  "timestamp": 1234567890.123,
  "inference_time_ms": 1.5,
  "predictions": [
    {"class_id": 0, "class_name": "unknown", "confidence": 0.1},
    {"class_id": 1, "class_name": "bebop_1", "confidence": 0.7},
    {"class_id": 2, "class_name": "membo_1", "confidence": 0.2}
  ],
  "top_class": 1,
  "top_confidence": 0.7
}
```

### Classes
- `0`: unknown (no drone detected)
- `1`: bebop_1 (Parrot Bebop drone)
- `2`: membo_1 (DJI Mavic/Membo drone)

## Valgrind Memory Leak Detection

### CUDA Kernel Tests
```bash
valgrind --leak-check=full --show-leak-kinds=all --error-exitcode=1 \
  ./tests/valgrind_test_cuda
```

Tests all 5 CUDA kernels:
- `geometric_dive_trajectory`
- `spiral_dive_trajectory`
- `sine_dive_trajectory`
- `jink_trajectory`
- `lut_interpolate`

### TensorRT Inference Tests
```bash
valgrind --leak-check=full --show-leak-kinds=all --error-exitcode=1 \
  ./tests/valgrind_test_trt
```

Runs 1000 TensorRT inference iterations with full memory tracking.

## CI Integration

The tests are integrated into the CI pipeline (`.github/workflows/ci.yml`):

```yaml
- name: Run E2E Integration Tests (Jetson)
  if: runner.os == 'Linux' && contains(github.event.comment.body, 'jetson')
  run: |
    export Q250_JETSON_ORIN=1
    ./scripts/run_e2e_integration.sh --valgrind
```

## Troubleshooting

### Common Issues

| Issue | Solution |
|-------|----------|
| `TensorRT engine not found` | Run `./scripts/jetson_pipeline.sh --stage calibrate` |
| `CUDA library not found` | Run `./build_cuda.sh Release` |
| `Valgrind not installed` | `sudo apt install valgrind` |
| `DLA not available` | Check `nvidia-smi -q` for DLA cores |
| `Frame drop rate > 0.1%` | Check thermal throttling with `tegrastats` |

### Performance Tuning

1. **Enable MAXN power mode**: `sudo nvpmodel -m 0 && sudo jetson_clocks`
2. **Use DLA for INT8**: Add `--dla` flag to runner
3. **Batch inference**: Modify pipeline to batch multiple frames
4. **CUDA Graphs**: Enable for repeated inference patterns

## Artifacts

Test run produces:
- `e2e_results/e2e_results.xml` - JUnit XML results
- `e2e_results/e2e_report.html` - HTML test report
- `e2e_results/e2e_test.log` - Full test log
- `e2e_results/valgrind_test.log` - Valgrind output
- `e2e_results/e2e_summary.txt` - Summary report

## References

- [TensorRT Developer Guide](https://docs.nvidia.com/deeplearning/tensorrt/developer-guide/)
- [Jetson Orin DLA Documentation](https://docs.nvidia.com/jetson/archives/l4t-archived/l4t-351/index.html#page/Tegra%20Linux%20Driver%20Package%20Development%20Guide%2Fdeep_learning_accelerator.html)
- [Valgrind Manual](https://valgrind.org/docs/manual/manual.html)
- [Q250-V3-Opti Deployment Guide](./DEPLOYMENT_GUIDE.md)