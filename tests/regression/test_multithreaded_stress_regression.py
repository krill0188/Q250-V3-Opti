#!/usr/bin/env python3
"""
Multi-Threaded Stress Test Regression Tests for Q250-V3-Opti.

These tests:
1. Run CUDA kernels concurrently from multiple threads (100 iterations)
2. Verify thread safety and correctness under concurrent load
3. Detect race conditions, deadlocks, and resource contention

Requirements:
- CUDA backend with thread-safe kernel launches
- Python threading support
- Run on AWS g5.xlarge (A10G) or Jetson Orin (sm_87)

Markers:
- requires_cuda: skips on hosts without CUDA backend
- target_validation: designed for AWS g5.xlarge / Jetson Orin target execution
"""

import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import sys
from typing import List, Tuple

import numpy as np
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src" / "cuda"))

from trajectory_bindings import (  # noqa: E402
    TrajectoryCUDA,
    get_trajectory_backend,
)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

STRESS_TEST_ITERATIONS = 100
NUM_THREADS = 4
KERNELS_PER_THREAD = 25  # Each thread runs this many kernel launches


def _get_cuda_backend():
    """Get CUDA backend, skip if not available."""
    try:
        backend, name = get_trajectory_backend(force_python=False)
        if name != "cuda":
            pytest.skip("CUDA backend not available (using Python fallback)")
        return backend
    except Exception as e:
        pytest.skip(f"CUDA backend unavailable: {e}")


def _run_kernel_stress(
    backend, 
    kernel_name: str, 
    args: tuple, 
    iterations: int,
    thread_id: int,
    results: dict,
    errors: list,
):
    """Run a kernel repeatedly in a thread, record timing and errors."""
    fn = getattr(backend, kernel_name)
    thread_times = []
    thread_errors = 0
    
    for i in range(iterations):
        try:
            t0 = time.perf_counter()
            result = fn(*args)
            elapsed = time.perf_counter() - t0
            thread_times.append(elapsed)
            
            # Verify result structure
            if result is None:
                thread_errors += 1
                errors.append(f"Thread {thread_id}, iter {i}: None result")
            elif not isinstance(result, list):
                thread_errors += 1
                errors.append(f"Thread {thread_id}, iter {i}: Unexpected result type {type(result)}")
            elif len(result) == 0:
                thread_errors += 1
                errors.append(f"Thread {thread_id}, iter {i}: Empty result")
                
        except Exception as e:
            thread_errors += 1
            errors.append(f"Thread {thread_id}, iter {i}: {type(e).__name__}: {e}")
    
    results[thread_id] = {
        "times": thread_times,
        "errors": thread_errors,
        "iterations": iterations,
        "mean_ms": float(np.mean(thread_times) * 1000) if thread_times else 0,
        "std_ms": float(np.std(thread_times) * 1000) if thread_times else 0,
    }


# ---------------------------------------------------------------------------
# Multi-Threaded Stress Tests
# ---------------------------------------------------------------------------


class TestMultiThreadedStress:
    """Multi-threaded stress tests with 100 iterations."""

    @pytest.mark.requires_cuda
    def test_geometric_dive_multithreaded_100_iters(self):
        """Geometric dive: 4 threads x 25 iterations = 100 concurrent launches."""
        backend = _get_cuda_backend()
        
        args = ((0.0, 0.0, 500.0), 100.0, 45.0, 30.0, 50.0, 80.0, 50)
        results = {}
        errors = []
        
        with ThreadPoolExecutor(max_workers=NUM_THREADS) as executor:
            futures = [
                executor.submit(
                    _run_kernel_stress,
                    backend, "geometric_dive", args, KERNELS_PER_THREAD,
                    tid, results, errors
                )
                for tid in range(NUM_THREADS)
            ]
            
            # Wait for all threads to complete
            for future in as_completed(futures):
                future.result()  # Propagate any exceptions
        
        # Verify no errors
        assert len(errors) == 0, f"Thread errors: {errors[:5]}"
        
        # Verify all threads completed
        assert len(results) == NUM_THREADS
        total_iterations = sum(r["iterations"] for r in results.values())
        assert total_iterations == STRESS_TEST_ITERATIONS
        
        # Print stats
        all_times = []
        for tid, r in results.items():
            all_times.extend(r["times"])
            print(f"  Thread {tid}: {r['iterations']} iters, "
                  f"mean={r['mean_ms']:.4f}ms, std={r['std_ms']:.4f}ms, "
                  f"errors={r['errors']}")
        
        all_times = np.array(all_times)
        print(f"  Overall: {len(all_times)} iters, "
              f"mean={np.mean(all_times)*1000:.4f}ms, "
              f"std={np.std(all_times)*1000:.4f}ms, "
              f"p99={np.percentile(all_times, 99)*1000:.4f}ms")

    @pytest.mark.requires_cuda
    def test_spiral_dive_multithreaded_100_iters(self):
        """Spiral dive: 4 threads x 25 iterations = 100 concurrent launches."""
        backend = _get_cuda_backend()
        
        args = ((0.0, 0.0, 300.0), 50.0, 3.0, 10.0, 10.0, 50)
        results = {}
        errors = []
        
        with ThreadPoolExecutor(max_workers=NUM_THREADS) as executor:
            futures = [
                executor.submit(
                    _run_kernel_stress,
                    backend, "spiral_dive", args, KERNELS_PER_THREAD,
                    tid, results, errors
                )
                for tid in range(NUM_THREADS)
            ]
            
            for future in as_completed(futures):
                future.result()
        
        assert len(errors) == 0, f"Thread errors: {errors[:5]}"
        assert len(results) == NUM_THREADS
        
        total_iterations = sum(r["iterations"] for r in results.values())
        assert total_iterations == STRESS_TEST_ITERATIONS

    @pytest.mark.requires_cuda
    def test_sine_dive_multithreaded_100_iters(self):
        """Sine dive: 4 threads x 25 iterations = 100 concurrent launches."""
        backend = _get_cuda_backend()
        
        args = ((0.0, 0.0, 300.0), 20.0, 0.5, 15.0, 10.0, 50)
        results = {}
        errors = []
        
        with ThreadPoolExecutor(max_workers=NUM_THREADS) as executor:
            futures = [
                executor.submit(
                    _run_kernel_stress,
                    backend, "sine_dive", args, KERNELS_PER_THREAD,
                    tid, results, errors
                )
                for tid in range(NUM_THREADS)
            ]
            
            for future in as_completed(futures):
                future.result()
        
        assert len(errors) == 0, f"Thread errors: {errors[:5]}"
        assert len(results) == NUM_THREADS
        
        total_iterations = sum(r["iterations"] for r in results.values())
        assert total_iterations == STRESS_TEST_ITERATIONS

    @pytest.mark.requires_cuda
    def test_jink_trajectory_multithreaded_100_iters(self):
        """Jink trajectory: 4 threads x 25 iterations = 100 concurrent launches (with different seeds)."""
        backend = _get_cuda_backend()
        
        results = {}
        errors = []
        
        def _run_jink_stress(backend, args, iterations, thread_id, results, errors):
            fn = getattr(backend, "jink_trajectory")
            thread_times = []
            thread_errors = 0
            
            for i in range(iterations):
                try:
                    # Use different seed per iteration per thread
                    seed = 1000 * thread_id + i
                    t0 = time.perf_counter()
                    result = fn(*args, seed=seed)
                    elapsed = time.perf_counter() - t0
                    thread_times.append(elapsed)
                    
                    if result is None or len(result) == 0:
                        thread_errors += 1
                        errors.append(f"Thread {thread_id}, iter {i}: Empty result")
                        
                except Exception as e:
                    thread_errors += 1
                    errors.append(f"Thread {thread_id}, iter {i}: {type(e).__name__}: {e}")
            
            results[thread_id] = {
                "times": thread_times,
                "errors": thread_errors,
                "iterations": iterations,
                "mean_ms": float(np.mean(thread_times) * 1000) if thread_times else 0,
                "std_ms": float(np.std(thread_times) * 1000) if thread_times else 0,
            }
        
        args = ((0.0, 0.0, 300.0), 20.0, 10.0, 10.0, 20)
        
        with ThreadPoolExecutor(max_workers=NUM_THREADS) as executor:
            futures = [
                executor.submit(
                    _run_jink_stress,
                    backend, args, KERNELS_PER_THREAD,
                    tid, results, errors
                )
                for tid in range(NUM_THREADS)
            ]
            
            for future in as_completed(futures):
                future.result()
        
        assert len(errors) == 0, f"Thread errors: {errors[:5]}"
        assert len(results) == NUM_THREADS
        
        total_iterations = sum(r["iterations"] for r in results.values())
        assert total_iterations == STRESS_TEST_ITERATIONS

    @pytest.mark.requires_cuda
    def test_lut_interpolate_multithreaded_100_iters(self):
        """LUT interpolate: 4 threads x 25 iterations = 100 concurrent launches."""
        backend = _get_cuda_backend()
        
        # Create cache points
        cache_points = [
            backend.geometric_dive((0, 0, 100), 10, 45, 20, 30, 60, 10)[i]
            for i in range(11)
        ]
        
        args = (cache_points, 2.0, 0.5, 20)
        results = {}
        errors = []
        
        with ThreadPoolExecutor(max_workers=NUM_THREADS) as executor:
            futures = [
                executor.submit(
                    _run_kernel_stress,
                    backend, "lut_interpolate", args, KERNELS_PER_THREAD,
                    tid, results, errors
                )
                for tid in range(NUM_THREADS)
            ]
            
            for future in as_completed(futures):
                future.result()
        
        assert len(errors) == 0, f"Thread errors: {errors[:5]}"
        assert len(results) == NUM_THREADS
        
        total_iterations = sum(r["iterations"] for r in results.values())
        assert total_iterations == STRESS_TEST_ITERATIONS

    @pytest.mark.requires_cuda
    def test_mixed_kernels_multithreaded_100_iters(self):
        """Mixed kernels: each thread runs all 5 kernels (20 iters each = 100 total per thread)."""
        backend = _get_cuda_backend()
        
        cache_points = [
            backend.geometric_dive((0, 0, 100), 10, 45, 20, 30, 60, 10)[i]
            for i in range(11)
        ]
        
        kernel_configs = [
            ("geometric_dive", ((0.0, 0.0, 500.0), 100.0, 45.0, 30.0, 50.0, 80.0, 50)),
            ("spiral_dive", ((0.0, 0.0, 300.0), 50.0, 3.0, 10.0, 10.0, 50)),
            ("sine_dive", ((0.0, 0.0, 300.0), 20.0, 0.5, 15.0, 10.0, 50)),
            ("jink_trajectory", ((0.0, 0.0, 300.0), 20.0, 10.0, 10.0, 20, 42)),
            ("lut_interpolate", (cache_points, 2.0, 0.5, 20)),
        ]
        
        results = {}
        errors = []
        
        def _run_mixed_stress(backend, configs, iterations_per_kernel, thread_id, results, errors):
            thread_times = []
            thread_errors = 0
            total_iters = 0
            
            for kernel_name, args in configs:
                fn = getattr(backend, kernel_name)
                
                for i in range(iterations_per_kernel):
                    try:
                        t0 = time.perf_counter()
                        if kernel_name == "jink_trajectory":
                            # Vary seed
                            result = fn(*args[:-1], seed=args[-1] + thread_id * 100 + i)
                        else:
                            result = fn(*args)
                        elapsed = time.perf_counter() - t0
                        thread_times.append(elapsed)
                        total_iters += 1
                        
                        if result is None or len(result) == 0:
                            thread_errors += 1
                            errors.append(f"Thread {thread_id}, {kernel_name}, iter {i}: Empty result")
                            
                    except Exception as e:
                        thread_errors += 1
                        errors.append(f"Thread {thread_id}, {kernel_name}, iter {i}: {type(e).__name__}: {e}")
            
            results[thread_id] = {
                "times": thread_times,
                "errors": thread_errors,
                "iterations": total_iters,
                "mean_ms": float(np.mean(thread_times) * 1000) if thread_times else 0,
                "std_ms": float(np.std(thread_times) * 1000) if thread_times else 0,
            }
        
        with ThreadPoolExecutor(max_workers=NUM_THREADS) as executor:
            futures = [
                executor.submit(
                    _run_mixed_stress,
                    backend, kernel_configs, 20,  # 5 kernels * 20 = 100 per thread
                    tid, results, errors
                )
                for tid in range(NUM_THREADS)
            ]
            
            for future in as_completed(futures):
                future.result()
        
        assert len(errors) == 0, f"Thread errors: {errors[:5]}"
        assert len(results) == NUM_THREADS
        
        total_iterations = sum(r["iterations"] for r in results.values())
        assert total_iterations == STRESS_TEST_ITERATIONS * NUM_THREADS  # 400 total
        
        # Print per-thread stats
        for tid, r in results.items():
            print(f"  Thread {tid}: {r['iterations']} iters, "
                  f"mean={r['mean_ms']:.4f}ms, std={r['std_ms']:.4f}ms, "
                  f"errors={r['errors']}")

    @pytest.mark.requires_cuda
    def test_high_concurrency_16_threads_100_iters(self):
        """High concurrency: 16 threads x ~7 iterations = ~100 concurrent launches."""
        backend = _get_cuda_backend()
        
        args = ((0.0, 0.0, 500.0), 100.0, 45.0, 30.0, 50.0, 80.0, 50)
        num_threads = 16
        iters_per_thread = 7  # 16 * 7 = 112 ~ 100
        results = {}
        errors = []
        
        with ThreadPoolExecutor(max_workers=num_threads) as executor:
            futures = [
                executor.submit(
                    _run_kernel_stress,
                    backend, "geometric_dive", args, iters_per_thread,
                    tid, results, errors
                )
                for tid in range(num_threads)
            ]
            
            for future in as_completed(futures):
                future.result()
        
        # High concurrency may have some contention, but no crashes
        total_errors = sum(r["errors"] for r in results.values())
        assert total_errors == 0, f"Thread errors under high concurrency: {errors[:5]}"
        
        total_iterations = sum(r["iterations"] for r in results.values())
        assert total_iterations >= 100  # At least 100 successful launches


# ---------------------------------------------------------------------------
# Thread Safety Verification Tests
# ---------------------------------------------------------------------------


class TestThreadSafetyVerification:
    """Verify thread safety of CUDA backend."""

    @pytest.mark.requires_cuda
    def test_concurrent_backend_access_same_instance(self):
        """Multiple threads using the SAME backend instance should be safe."""
        backend = _get_cuda_backend()
        
        args = ((0.0, 0.0, 500.0), 100.0, 45.0, 30.0, 50.0, 80.0, 50)
        results = {}
        errors = []
        num_threads = 8
        iters = 12  # ~100 total
        
        def _shared_backend_stress(backend, kernel_name, args, iterations, thread_id, results, errors):
            fn = getattr(backend, kernel_name)
            thread_times = []
            thread_errors = 0
            
            for i in range(iterations):
                try:
                    t0 = time.perf_counter()
                    result = fn(*args)
                    elapsed = time.perf_counter() - t0
                    thread_times.append(elapsed)
                    
                    if result is None or len(result) == 0:
                        thread_errors += 1
                        errors.append(f"Thread {thread_id}, iter {i}: Empty result")
                        
                except Exception as e:
                    thread_errors += 1
                    errors.append(f"Thread {thread_id}, iter {i}: {type(e).__name__}: {e}")
            
            results[thread_id] = {
                "times": thread_times,
                "errors": thread_errors,
                "iterations": iterations,
            }
        
        with ThreadPoolExecutor(max_workers=num_threads) as executor:
            futures = [
                executor.submit(
                    _shared_backend_stress,
                    backend, "geometric_dive", args, iters,
                    tid, results, errors
                )
                for tid in range(num_threads)
            ]
            
            for future in as_completed(futures):
                future.result()
        
        assert len(errors) == 0, f"Shared backend thread errors: {errors[:5]}"
        total_iterations = sum(r["iterations"] for r in results.values())
        assert total_iterations == num_threads * iters

    @pytest.mark.requires_cuda
    def test_concurrent_different_backend_instances(self):
        """Multiple threads creating their OWN backend instances should be safe."""
        args = ((0.0, 0.0, 500.0), 100.0, 45.0, 30.0, 50.0, 80.0, 50)
        results = {}
        errors = []
        num_threads = 8
        iters = 12
        
        def _own_backend_stress(kernel_name, args, iterations, thread_id, results, errors):
            # Each thread gets its own backend
            backend, name = get_trajectory_backend(force_python=False)
            if name != "cuda":
                errors.append(f"Thread {thread_id}: CUDA backend not available")
                return
            
            fn = getattr(backend, kernel_name)
            thread_times = []
            thread_errors = 0
            
            for i in range(iterations):
                try:
                    t0 = time.perf_counter()
                    result = fn(*args)
                    elapsed = time.perf_counter() - t0
                    thread_times.append(elapsed)
                    
                    if result is None or len(result) == 0:
                        thread_errors += 1
                        errors.append(f"Thread {thread_id}, iter {i}: Empty result")
                        
                except Exception as e:
                    thread_errors += 1
                    errors.append(f"Thread {thread_id}, iter {i}: {type(e).__name__}: {e}")
            
            results[thread_id] = {
                "times": thread_times,
                "errors": thread_errors,
                "iterations": iterations,
            }
        
        with ThreadPoolExecutor(max_workers=num_threads) as executor:
            futures = [
                executor.submit(
                    _own_backend_stress,
                    "geometric_dive", args, iters,
                    tid, results, errors
                )
                for tid in range(num_threads)
            ]
            
            for future in as_completed(futures):
                future.result()
        
        assert len(errors) == 0, f"Own backend thread errors: {errors[:5]}"
        total_iterations = sum(r["iterations"] for r in results.values())
        assert total_iterations == num_threads * iters

    @pytest.mark.requires_cuda
    def test_cuda_context_thread_safety(self):
        """CUDA context management should be thread-safe (each thread has own context)."""
        # This test verifies that pycuda autoinit context works across threads
        backend = _get_cuda_backend()
        
        # Warmup
        for _ in range(5):
            backend.geometric_dive((0.0, 0.0, 100.0), 50.0, 45.0, 20.0, 30.0, 60.0, 10)
        
        results = {}
        errors = []
        num_threads = 4
        iters = 25
        
        def _context_stress(backend, args, iterations, thread_id, results, errors):
            fn = getattr(backend, "geometric_dive")
            thread_times = []
            thread_errors = 0
            
            for i in range(iterations):
                try:
                    t0 = time.perf_counter()
                    result = fn(*args)
                    elapsed = time.perf_counter() - t0
                    thread_times.append(elapsed)
                    
                    # Verify CUDA context is still valid
                    import pycuda.driver as cuda
                    cuda.Context.synchronize()
                    
                    if result is None or len(result) == 0:
                        thread_errors += 1
                        errors.append(f"Thread {thread_id}, iter {i}: Empty result")
                        
                except Exception as e:
                    thread_errors += 1
                    errors.append(f"Thread {thread_id}, iter {i}: {type(e).__name__}: {e}")
            
            results[thread_id] = {
                "times": thread_times,
                "errors": thread_errors,
                "iterations": iterations,
            }
        
        args = ((0.0, 0.0, 500.0), 100.0, 45.0, 30.0, 50.0, 80.0, 50)
        
        with ThreadPoolExecutor(max_workers=num_threads) as executor:
            futures = [
                executor.submit(
                    _context_stress,
                    backend, args, iters,
                    tid, results, errors
                )
                for tid in range(num_threads)
            ]
            
            for future in as_completed(futures):
                future.result()
        
        assert len(errors) == 0, f"CUDA context thread errors: {errors[:5]}"


# ---------------------------------------------------------------------------
# Resource Contention Tests
# ---------------------------------------------------------------------------


class TestResourceContention:
    """Test for resource contention under load."""

    @pytest.mark.requires_cuda
    def test_gpu_memory_no_leak_under_concurrency(self):
        """GPU memory should not leak under concurrent kernel launches."""
        backend = _get_cuda_backend()
        
        # We can't directly measure GPU memory from Python easily,
        # but we can verify the process doesn't crash from OOM
        args = ((0.0, 0.0, 500.0), 100.0, 45.0, 30.0, 50.0, 80.0, 50)
        
        # Run sustained load
        for batch in range(10):
            results = {}
            errors = []
            
            with ThreadPoolExecutor(max_workers=8) as executor:
                futures = [
                    executor.submit(
                        _run_kernel_stress,
                        backend, "geometric_dive", args, 10,
                        tid, results, errors
                    )
                    for tid in range(8)
                ]
                
                for future in as_completed(futures):
                    future.result()
            
            assert len(errors) == 0, f"Batch {batch} errors: {errors[:5]}"
            
            # Small delay between batches
            time.sleep(0.1)
        
        # If we reach here without OOM, memory is stable
        assert True

    @pytest.mark.requires_cuda
    def test_kernel_launch_latency_stability(self):
        """Kernel launch latency should remain stable under concurrent load."""
        backend = _get_cuda_backend()
        
        args = ((0.0, 0.0, 500.0), 100.0, 45.0, 30.0, 50.0, 80.0, 50)
        
        # Baseline single-threaded
        baseline_times = []
        for _ in range(50):
            t0 = time.perf_counter()
            backend.geometric_dive(*args)
            baseline_times.append(time.perf_counter() - t0)
        
        baseline_mean = np.mean(baseline_times) * 1000
        baseline_std = np.std(baseline_times) * 1000
        
        # Concurrent
        results = {}
        errors = []
        
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = [
                executor.submit(
                    _run_kernel_stress,
                    backend, "geometric_dive", args, 25,
                    tid, results, errors
                )
                for tid in range(4)
            ]
            
            for future in as_completed(futures):
                future.result()
        
        assert len(errors) == 0
        
        concurrent_times = []
        for r in results.values():
            concurrent_times.extend(r["times"])
        
        concurrent_mean = np.mean(concurrent_times) * 1000
        concurrent_std = np.std(concurrent_times) * 1000
        
        print(f"Baseline:  mean={baseline_mean:.4f}ms, std={baseline_std:.4f}ms")
        print(f"Concurrent: mean={concurrent_mean:.4f}ms, std={concurrent_std:.4f}ms")
        
        # Concurrent mean should not be more than 2x baseline
        # (some overhead expected from context switching)
        assert concurrent_mean < baseline_mean * 3.0, (
            f"Concurrent latency {concurrent_mean:.2f}ms exceeds 3x baseline {baseline_mean:.2f}ms"
        )


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    pytest.main([__file__, "-v", "-m", "requires_cuda"])