"""Q250-V3-Opti CUDA/TensorRT regression test suite.

Provides test fixtures and benchmarks for detecting performance and correctness
regressions across CUDA kernels and TensorRT engines.

Designed to run on:
- Jetson Orin (sm_87) target hardware — full GPU execution
- AWS g5.xlarge (A10G, sm_86) — cloud GPU validation
- CPU-only CI hosts — Python fallback + mock-based testing

Usage:
    pytest tests/regression/           # Run all regression tests
    python tests/regression/runner.py  # CLI regression runner with JSON report
"""
