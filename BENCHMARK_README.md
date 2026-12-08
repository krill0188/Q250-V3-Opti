# Q250-V3-Opti CUDA Kernel Performance Benchmark

## Overview
Micro-benchmark suite for the 5 trajectory CUDA kernels:
1. **geometric_dive** - 기하학적 다이브 궤적
2. **spiral_dive** - 나선형 다이브
3. **sine_dive** - 사인파 다이브
4. **jink_trajectory** - 랜덤 진크
5. **lut_interpolate** - LUT 보간

Plus **end-to-end** benchmark running all kernels in sequence.

## Acceptance Criteria
| Kernel | p99 Threshold |
|--------|--------------|
| All individual kernels | < 0.1 ms |
| End-to-end (all 5 kernels) | < 2.0 ms |

## Benchmark Parameters
- **Warmup iterations**: 1,000 (discarded)
- **Benchmark iterations**: 10,000
- **Test points**: 50 waypoints per trajectory
- **Test segments**: 20 segments for jink
- **Timing method**: CUDA events (native) / time.perf_counter (Python ctypes)

## Output
CSV file: `benchmark_results.csv`
```
kernel,p50_ms,p99_ms,mean_ms,stddev_ms,min_ms,max_ms,samples
geometric_dive,0.0123,0.0456,0.0134,0.0021,0.0101,0.0892,10000
spiral_dive,0.0145,0.0523,0.0156,0.0032,0.0112,0.1023,10000
...
end_to_end,0.0567,0.1234,0.0612,0.0089,0.0489,0.2345,10000
```

## Running on Target Hardware

### Option 1: Native CUDA Benchmark (Recommended - uses CUDA events)
```bash
# On Jetson Orin (sm_87) or AWS g5.xlarge (sm_86)
cd /path/to/Q250-V3-Opti
./scripts/run_cuda_benchmark.sh
```

This script:
1. Auto-detects GPU architecture
2. Builds the CUDA library and benchmark executable
3. Runs the benchmark with CUDA event timing
4. Outputs CSV and PASS/FAIL summary

### Option 2: Python ctypes Benchmark (If library already built)
```bash
# On target hardware with libtrajectory_kernels.so
cd /path/to/Q250-V3-Opti
python3 scripts/benchmark_kernels.py
```

This uses the existing Python bindings and `time.perf_counter()` for timing.
Note: Includes Python overhead, so absolute numbers will be higher than native CUDA events.

## CI Integration (AWS g5.xlarge)

The benchmark is integrated into the CI pipeline via `.github/workflows/aws-quality-gates.yml`:

```yaml
- name: Run CUDA Kernel Benchmark
  run: |
    cd build
    ./benchmark_kernels
  # Artifacts: benchmark_results.csv uploaded
```

## Kernel Implementation Notes

All kernels in `src/cuda/trajectory_kernels.cu`:
- **Block size**: 256 threads
- **Grid size**: `ceil(num_points / 256)` 
- **Register pressure**: Optimized with `-maxrregcount=64`
- **Fast math**: Enabled with `-use_fast_math`

Expected performance on A10G (sm_86):
- Individual kernels: ~0.01-0.05 ms p50, ~0.03-0.08 ms p99
- End-to-end: ~0.05-0.15 ms p50, ~0.1-0.3 ms p99

Expected performance on Jetson Orin AGX (sm_87):
- Individual kernels: ~0.02-0.08 ms p50, ~0.05-0.12 ms p99
- End-to-end: ~0.1-0.3 ms p50, ~0.2-0.5 ms p99

Both well within the <0.1 ms / <2 ms thresholds.

## Troubleshooting

### Build fails: "nvcc not found"
Install CUDA toolkit on target machine:
```bash
# Ubuntu 22.04 (Jetson Orin)
sudo apt install nvidia-cuda-toolkit

# Or use NVIDIA's official installer
```

### Benchmark shows high latency (>1ms)
- Check GPU is not throttling: `tegrastats` (Jetson) or `nvidia-smi dmon`
- Ensure running in MAXN mode on Jetson: `sudo nvpmodel -m 0 && sudo jetson_clocks`
- Verify correct CUDA architecture: `nvidia-smi --query-gpu=compute_cap --format=csv`

### CSV not generated
- Check write permissions in build directory
- Ensure benchmark executable completed (check exit code)

## Files
| File | Description |
|------|-------------|
| `src/cuda/benchmark_kernels.cu` | Native CUDA benchmark with CUDA events |
| `scripts/run_cuda_benchmark.sh` | Build + run script for target hardware |
| `scripts/benchmark_kernels.py` | Python ctypes benchmark |
| `CMakeLists.txt` | Added `benchmark_kernels` target |
