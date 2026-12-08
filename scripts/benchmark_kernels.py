#!/usr/bin/env python3
"""
Q250-V3-Opti: Python-based CUDA Kernel Benchmark
Uses ctypes bindings to benchmark kernels via the shared library.
Run on target hardware where libtrajectory_kernels.so is available.
"""

import ctypes
import time
import csv
import statistics
from pathlib import Path
from typing import List, Tuple
import sys

# Add project src to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src" / "cuda"))

from trajectory_bindings import (
    TrajectoryPoint, DiveTrajectoryParams, SpiralDiveParams,
    SineDiveParams, JinkParams, CachedTrajectory,
    TrajectoryCUDA, get_trajectory_backend
)

# Benchmark Configuration
WARMUP_ITERATIONS = 1000
BENCHMARK_ITERATIONS = 10000
TEST_NUM_POINTS = 50
TEST_NUM_SEGMENTS = 20

class KernelStats:
    def __init__(self, name: str):
        self.name = name
        self.latencies_ms: List[float] = []
    
    def add_latency(self, ms: float):
        self.latencies_ms.append(ms)
    
    def sort_latencies(self):
        self.latencies_ms.sort()
    
    def percentile(self, p: float) -> float:
        if not self.latencies_ms:
            return 0.0
        idx = int(p * (len(self.latencies_ms) - 1))
        return self.latencies_ms[idx]
    
    def mean(self) -> float:
        if not self.latencies_ms:
            return 0.0
        return sum(self.latencies_ms) / len(self.latencies_ms)
    
    def stddev(self) -> float:
        if len(self.latencies_ms) < 2:
            return 0.0
        m = self.mean()
        return statistics.stdev(self.latencies_ms)
    
    def print(self):
        print(f"{self.name:30s}: p50={self.percentile(0.50):.4f} ms, "
              f"p99={self.percentile(0.99):.4f} ms, "
              f"mean={self.mean():.4f} ms, "
              f"std={self.stddev():.4f} ms, "
              f"min={self.latencies_ms[0]:.4f}, max={self.latencies_ms[-1]:.4f}")
    
    def write_csv_row(self, writer: csv.writer):
        writer.writerow([
            self.name,
            f"{self.percentile(0.50):.6f}",
            f"{self.percentile(0.99):.6f}",
            f"{self.mean():.6f}",
            f"{self.stddev():.6f}",
            f"{self.latencies_ms[0]:.6f}",
            f"{self.latencies_ms[-1]:.6f}",
            len(self.latencies_ms)
        ])

def benchmark_geometric_dive(backend: TrajectoryCUDA, stats: KernelStats):
    """Benchmark geometric dive kernel via ctypes."""
    params = DiveTrajectoryParams(
        start_x=0.0, start_y=0.0, start_z=100.0,
        target_alt=50.0, dive_angle_deg=45.0,
        max_speed=25.0, max_dive_speed=30.0,
        max_dive_angle_deg=60.0, num_points=TEST_NUM_POINTS
    )
    
    # Warmup
    for _ in range(WARMUP_ITERATIONS):
        backend.geometric_dive((0, 0, 100), 50, 45, 25, 30, 60, TEST_NUM_POINTS)
    
    # Benchmark
    for _ in range(BENCHMARK_ITERATIONS):
        start = time.perf_counter()
        backend.geometric_dive((0, 0, 100), 50, 45, 25, 30, 60, TEST_NUM_POINTS)
        end = time.perf_counter()
        stats.add_latency((end - start) * 1000)  # Convert to ms

def benchmark_spiral_dive(backend: TrajectoryCUDA, stats: KernelStats):
    """Benchmark spiral dive kernel via ctypes."""
    # Warmup
    for _ in range(WARMUP_ITERATIONS):
        backend.spiral_dive((0, 0, 100), 50, 3, 10, 10, TEST_NUM_POINTS)
    
    # Benchmark
    for _ in range(BENCHMARK_ITERATIONS):
        start = time.perf_counter()
        backend.spiral_dive((0, 0, 100), 50, 3, 10, 10, TEST_NUM_POINTS)
        end = time.perf_counter()
        stats.add_latency((end - start) * 1000)

def benchmark_sine_dive(backend: TrajectoryCUDA, stats: KernelStats):
    """Benchmark sine dive kernel via ctypes."""
    # Warmup
    for _ in range(WARMUP_ITERATIONS):
        backend.sine_dive((0, 0, 100), 20, 0.5, 15, 10, TEST_NUM_POINTS)
    
    # Benchmark
    for _ in range(BENCHMARK_ITERATIONS):
        start = time.perf_counter()
        backend.sine_dive((0, 0, 100), 20, 0.5, 15, 10, TEST_NUM_POINTS)
        end = time.perf_counter()
        stats.add_latency((end - start) * 1000)

def benchmark_jink_trajectory(backend: TrajectoryCUDA, stats: KernelStats):
    """Benchmark jink trajectory kernel via ctypes."""
    # Warmup
    for _ in range(WARMUP_ITERATIONS):
        backend.jink_trajectory((0, 0, 100), 20, 10, 10, TEST_NUM_SEGMENTS, 0xDEADBEEF)
    
    # Benchmark
    for _ in range(BENCHMARK_ITERATIONS):
        start = time.perf_counter()
        backend.jink_trajectory((0, 0, 100), 20, 10, 10, TEST_NUM_SEGMENTS, 0xDEADBEEF)
        end = time.perf_counter()
        stats.add_latency((end - start) * 1000)

def benchmark_lut_interpolate(backend: TrajectoryCUDA, stats: KernelStats):
    """Benchmark LUT interpolate kernel via ctypes."""
    # Create cache
    cache_points = []
    for i in range(100):
        t = i / 99.0
        cache_points.append(TrajectoryPoint(
            10.0 * t, 5.0 * t, 100.0 - 50.0 * t,
            10.0, 5.0, -50.0, 10.0 * t
        ))
    
    # Warmup
    for _ in range(WARMUP_ITERATIONS):
        backend.lut_interpolate(cache_points, 2.0, 0.5, 50)
    
    # Benchmark
    for _ in range(BENCHMARK_ITERATIONS):
        start = time.perf_counter()
        backend.lut_interpolate(cache_points, 2.0, 0.5, 50)
        end = time.perf_counter()
        stats.add_latency((end - start) * 1000)

def benchmark_end_to_end(backend: TrajectoryCUDA, stats: KernelStats):
    """Benchmark all kernels in sequence."""
    cache_points = []
    for i in range(100):
        t = i / 99.0
        cache_points.append(TrajectoryPoint(
            10.0 * t, 5.0 * t, 100.0 - 50.0 * t,
            10.0, 5.0, -50.0, 10.0 * t
        ))
    
    # Warmup
    for _ in range(WARMUP_ITERATIONS):
        backend.geometric_dive((0, 0, 100), 50, 45, 25, 30, 60, TEST_NUM_POINTS)
        backend.spiral_dive((0, 0, 100), 50, 3, 10, 10, TEST_NUM_POINTS)
        backend.sine_dive((0, 0, 100), 20, 0.5, 15, 10, TEST_NUM_POINTS)
        backend.jink_trajectory((0, 0, 100), 20, 10, 10, TEST_NUM_SEGMENTS, 0xDEADBEEF)
        backend.lut_interpolate(cache_points, 2.0, 0.5, 50)
    
    # Benchmark
    for _ in range(BENCHMARK_ITERATIONS):
        start = time.perf_counter()
        backend.geometric_dive((0, 0, 100), 50, 45, 25, 30, 60, TEST_NUM_POINTS)
        backend.spiral_dive((0, 0, 100), 50, 3, 10, 10, TEST_NUM_POINTS)
        backend.sine_dive((0, 0, 100), 20, 0.5, 15, 10, TEST_NUM_POINTS)
        backend.jink_trajectory((0, 0, 100), 20, 10, 10, TEST_NUM_SEGMENTS, 0xDEADBEEF)
        backend.lut_interpolate(cache_points, 2.0, 0.5, 50)
        end = time.perf_counter()
        stats.add_latency((end - start) * 1000)

def main():
    print("=" * 80)
    print("Q250-V3-Opti CUDA Kernel Performance Benchmark (Python ctypes)")
    print(f"Warmup: {WARMUP_ITERATIONS}, Benchmark: {BENCHMARK_ITERATIONS}")
    print(f"Test params: num_points={TEST_NUM_POINTS}, num_segments={TEST_NUM_SEGMENTS}")
    print("=" * 80)
    
    # Get CUDA backend
    try:
        backend, name = get_trajectory_backend(force_python=False)
        print(f"Backend: {name}")
        if name == "python_fallback":
            print("WARNING: Using Python fallback (no CUDA acceleration)")
            print("Results will not reflect actual GPU performance!")
        print()
    except Exception as e:
        print(f"Failed to get backend: {e}")
        return 1
    
    # Run benchmarks
    geometric = KernelStats("geometric_dive")
    spiral = KernelStats("spiral_dive")
    sine = KernelStats("sine_dive")
    jink = KernelStats("jink_trajectory")
    lut = KernelStats("lut_interpolate")
    e2e = KernelStats("end_to_end")
    
    print("Running benchmarks...")
    print()
    
    print("[1/6] Geometric Dive... ", end="", flush=True)
    benchmark_geometric_dive(backend, geometric)
    geometric.sort_latencies()
    geometric.print()
    
    print("[2/6] Spiral Dive... ", end="", flush=True)
    benchmark_spiral_dive(backend, spiral)
    spiral.sort_latencies()
    spiral.print()
    
    print("[3/6] Sine Dive... ", end="", flush=True)
    benchmark_sine_dive(backend, sine)
    sine.sort_latencies()
    sine.print()
    
    print("[4/6] Jink Trajectory... ", end="", flush=True)
    benchmark_jink_trajectory(backend, jink)
    jink.sort_latencies()
    jink.print()
    
    print("[5/6] LUT Interpolate... ", end="", flush=True)
    benchmark_lut_interpolate(backend, lut)
    lut.sort_latencies()
    lut.print()
    
    print("[6/6] End-to-End... ", end="", flush=True)
    benchmark_end_to_end(backend, e2e)
    e2e.sort_latencies()
    e2e.print()
    
    print()
    print("=" * 80)
    print("SUMMARY: p99 Latency Check (<0.1 ms per kernel, <2 ms end-to-end)")
    print("=" * 80)
    
    all_pass = True
    kernels = [geometric, spiral, sine, jink, lut, e2e]
    thresholds = [0.1, 0.1, 0.1, 0.1, 0.1, 2.0]
    
    for kernel, threshold in zip(kernels, thresholds):
        p99 = kernel.percentile(0.99)
        pass_check = p99 < threshold
        all_pass = all_pass and pass_check
        status = "PASS" if pass_check else "FAIL"
        print(f"{kernel.name:30s}: p99={p99:.4f} ms  [{status}]")
    
    print(f"\nOverall: {'ALL TESTS PASSED' if all_pass else 'SOME TESTS FAILED'}")
    
    # Write CSV
    csv_path = PROJECT_ROOT / "benchmark_results.csv"
    with open(csv_path, 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(["kernel", "p50_ms", "p99_ms", "mean_ms", "stddev_ms", "min_ms", "max_ms", "samples"])
        geometric.write_csv_row(writer)
        spiral.write_csv_row(writer)
        sine.write_csv_row(writer)
        jink.write_csv_row(writer)
        lut.write_csv_row(writer)
        e2e.write_csv_row(writer)
    
    print(f"\nCSV written to: {csv_path}")
    
    return 0 if all_pass else 1

if __name__ == "__main__":
    sys.exit(main())
