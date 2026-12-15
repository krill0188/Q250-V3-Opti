"""Q250-V3-Opti Jetson Orin Phase 2 target-specific DoD validation modules.

Provides:
- dla_validator: DLA execution and layer assignment benchmarks
- int8_cache_manager: Native INT8 .calib cache generation and integrity verification
- power_thermal_profiler: tegrastats-based power/thermal profiling (MAXN mode)
- arm64_deploy_verifier: ARM64 sm_87 native binary deployment verification

Designed for Jetson Orin (sm_87) target execution with graceful degradation
on hosts without TensorRT/CUDA hardware.
"""

__all__ = [
    "dla_validator",
    "int8_cache_manager",
    "power_thermal_profiler",
    "arm64_deploy_verifier",
]
