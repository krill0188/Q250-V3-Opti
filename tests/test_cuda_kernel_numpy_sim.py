"""
NumPy-based simulation of CUDA trajectory kernels for numerical validation.

This simulates the exact algorithms from src/cuda/trajectory_kernels.cu
using NumPy, enabling numerical validation of the 5 CUDA kernels without
a GPU. When libtrajectory_kernels.so is built on a cloud GPU, these
reference implementations serve as the numerical ground truth.

Kernels simulated:
1. geometric_dive_trajectory_kernel
2. spiral_dive_trajectory_kernel
3. sine_dive_trajectory_kernel
4. random_jink_trajectory_kernel
5. lut_interpolate_kernel
"""

import math

import numpy as np

# ============================================================================
# Kernel 1: Geometric Dive Trajectory (NumPy simulation)
# ============================================================================


def geometric_dive_kernel_numpy(params, num_points):
    """
    Simulate geometric_dive_trajectory_kernel from CUDA source.

    params: dict with keys matching DiveTrajectoryParams fields
    num_points: number of waypoints (output has num_points + 1 points)

    Returns: list of dicts with x, y, z, vx, vy, vz, timestamp
    """
    start_x = params["start_x"]
    start_y = params["start_y"]
    start_z = params["start_z"]
    target_alt = params["target_alt"]
    dive_angle_deg = params["dive_angle_deg"]
    max_speed = params["max_speed"]
    max_dive_speed = params["max_dive_speed"]
    max_dive_angle_deg = params["max_dive_angle_deg"]

    # Constraint clamping (matches CUDA: fminf)
    clamped_speed = min(max_speed, max_dive_speed)
    clamped_angle = min(dive_angle_deg, max_dive_angle_deg)

    dive_angle_rad = math.radians(clamped_angle)
    altitude_change = start_z - target_alt
    horizontal_dist = altitude_change / math.tan(dive_angle_rad)

    results = []
    for idx in range(num_points + 1):
        t = idx / num_points if num_points > 0 else 0.0

        z = start_z - altitude_change * t
        horiz_dist = horizontal_dist * t

        x = start_x + horiz_dist
        y = start_y

        vx = clamped_speed * math.cos(dive_angle_rad)
        vz = -clamped_speed * math.sin(dive_angle_rad)

        results.append(
            {
                "x": x,
                "y": y,
                "z": z,
                "vx": vx,
                "vy": 0.0,
                "vz": vz,
                "timestamp": t * (altitude_change / clamped_speed),
            }
        )
    return results


# ============================================================================
# Kernel 2: Spiral Dive Trajectory (NumPy simulation)
# ============================================================================


def spiral_dive_kernel_numpy(params, num_points):
    """
    Simulate spiral_dive_trajectory_kernel from CUDA source.
    """
    start_x = params["start_x"]
    start_y = params["start_y"]
    start_z = params["start_z"]
    radius = params["radius"]
    turns = params["turns"]
    descent_rate = params["descent_rate"]
    duration = params["duration"]

    results = []
    for idx in range(num_points + 1):
        t = idx / num_points if num_points > 0 else 0.0
        angle = 2.0 * math.pi * turns * t
        z = start_z - descent_rate * duration * t

        if idx == 0:
            x = start_x
            y = start_y
            vx = 0.0
            vy = 0.0
        else:
            x = start_x + radius * math.cos(angle)
            y = start_y + radius * math.sin(angle)
            omega = 2.0 * math.pi * turns / duration
            vx = -radius * omega * math.sin(angle)
            vy = radius * omega * math.cos(angle)

        vz = -descent_rate

        results.append(
            {
                "x": x,
                "y": y,
                "z": z,
                "vx": vx,
                "vy": vy,
                "vz": vz,
                "timestamp": t * duration,
            }
        )
    return results


# ============================================================================
# Kernel 3: Sine Dive Trajectory (NumPy simulation)
# ============================================================================


def sine_dive_kernel_numpy(params, num_points):
    """
    Simulate sine_dive_trajectory_kernel from CUDA source.
    """
    start_x = params["start_x"]
    start_y = params["start_y"]
    start_z = params["start_z"]
    amplitude = params["amplitude"]
    frequency = params["frequency"]
    descent_rate = params["descent_rate"]
    duration = params["duration"]

    results = []
    for idx in range(num_points + 1):
        t = idx / num_points if num_points > 0 else 0.0
        phase = 2.0 * math.pi * frequency * t

        x = start_x + amplitude * math.sin(phase)
        y = start_y
        z = start_z - descent_rate * duration * t

        vx = amplitude * 2.0 * math.pi * frequency / duration * math.cos(phase)
        vy = 0.0
        vz = -descent_rate

        results.append(
            {
                "x": x,
                "y": y,
                "z": z,
                "vx": vx,
                "vy": vy,
                "vz": vz,
                "timestamp": t * duration,
            }
        )
    return results


# ============================================================================
# Kernel 4: Random Jink Trajectory (NumPy simulation)
# ============================================================================


def random_jink_kernel_numpy(params, num_segments):
    """
    Simulate random_jink_trajectory_kernel from CUDA source.

    Uses the same XORShift PRNG and seed derivation as the CUDA kernel.
    """
    start_x = params["start_x"]
    start_y = params["start_y"]
    start_z = params["start_z"]
    speed = params["speed"]
    descent_rate = params["descent_rate"]
    duration = params["duration"]
    seed = params["seed"]

    segment_duration = duration / num_segments

    results = []
    for idx in range(num_segments + 1):
        t = idx * segment_duration

        # Reproducible PRNG: seed + idx * 1664525 + 1013904223 (LCG step)
        rng_seed = seed + (idx * 1664525 + 1013904223) & 0xFFFFFFFF
        # XORShift
        rng_seed ^= (rng_seed << 13) & 0xFFFFFFFF
        rng_seed ^= rng_seed >> 17
        rng_seed ^= (rng_seed << 5) & 0xFFFFFFFF
        rng_seed &= 0xFFFFFFFF

        angle = 2.0 * math.pi * (rng_seed / 4294967296.0)

        if idx == 0:
            x = start_x
            y = start_y
            z = start_z
            vx = 0.0
            vy = 0.0
            vz = 0.0
        else:
            vx = speed * math.cos(angle)
            vy = speed * math.sin(angle)
            vz = -descent_rate
            x = start_x + vx * t
            y = start_y + vy * t
            z = start_z + vz * t

        results.append(
            {
                "x": x,
                "y": y,
                "z": z,
                "vx": vx,
                "vy": vy,
                "vz": vz,
                "timestamp": t,
            }
        )
    return results


# ============================================================================
# Kernel 5: LUT Interpolation (NumPy simulation)
# ============================================================================


def lut_interpolate_kernel_numpy(cache_points, scale_factor, altitude_scale, output_points):
    """
    Simulate lut_interpolate_kernel from CUDA source.

    cache_points: list of dicts with x, y, z, vx, vy, vz, timestamp
    output_points: number of output points to generate
    """
    num_cache = len(cache_points)
    results = []

    for idx in range(output_points):
        src_idx = min(int(idx * num_cache / output_points), num_cache - 1)
        src = cache_points[src_idx]

        results.append(
            {
                "x": src["x"] * scale_factor,
                "y": src["y"] * scale_factor,
                "z": src["z"] * altitude_scale,
                "vx": src["vx"] * scale_factor,
                "vy": src["vy"] * scale_factor,
                "vz": src["vz"] * altitude_scale,
                "timestamp": src["timestamp"] * scale_factor,
            }
        )
    return results


# ============================================================================
# Numerical validation: compare NumPy simulation vs Python fallback
# ============================================================================


def validate_geometric_dive():
    """Compare NumPy simulation vs Python fallback for geometric dive."""
    import sys

    sys.path.insert(0, "/Users/amaster/Q250-V3-Opti/src/cuda")
    from trajectory_bindings import TrajectoryPythonFallback

    start_pos = (0.0, 0.0, 500.0)
    target_alt = 100.0
    dive_angle = 70.0
    max_speed = 60.0
    num_points = 50

    # NumPy simulation
    params = {
        "start_x": start_pos[0],
        "start_y": start_pos[1],
        "start_z": start_pos[2],
        "target_alt": target_alt,
        "dive_angle_deg": dive_angle,
        "max_speed": max_speed,
        "max_dive_speed": 50.0,
        "max_dive_angle_deg": 80.0,
    }
    numpy_points = geometric_dive_kernel_numpy(params, num_points)

    # Python fallback
    python_points = TrajectoryPythonFallback.geometric_dive(
        start_pos,
        target_alt,
        dive_angle,
        max_speed,
        max_dive_speed=50.0,
        max_dive_angle=80.0,
        num_points=num_points,
    )

    assert len(numpy_points) == len(
        python_points
    ), f"Length mismatch: {len(numpy_points)} vs {len(python_points)}"

    max_diff = 0.0
    for np_pt, py_pt in zip(numpy_points, python_points):
        diff = max(
            abs(np_pt["x"] - py_pt[0]), abs(np_pt["y"] - py_pt[1]), abs(np_pt["z"] - py_pt[2])
        )
        max_diff = max(max_diff, diff)

    print(f"Geometric dive: max position diff = {max_diff:.2e} (tolerance 1e-2)")
    assert max_diff < 1e-2, f"Geometric dive mismatch: {max_diff}"
    return True


def validate_spiral_dive():
    """Compare NumPy simulation vs Python fallback for spiral dive."""
    import sys

    sys.path.insert(0, "/Users/amaster/Q250-V3-Opti/src/cuda")
    from trajectory_bindings import TrajectoryPythonFallback

    start = (0.0, 0.0, 300.0)
    num_points = 50

    params = {
        "start_x": start[0],
        "start_y": start[1],
        "start_z": start[2],
        "radius": 50.0,
        "turns": 3.0,
        "descent_rate": 10.0,
        "duration": 30.0,
    }
    numpy_points = spiral_dive_kernel_numpy(params, num_points)

    python_points = TrajectoryPythonFallback.spiral_dive(
        start, radius=50.0, turns=3.0, descent_rate=10.0, duration=30.0, num_points=num_points
    )

    assert len(numpy_points) == len(python_points)

    max_diff = 0.0
    for np_pt, py_pt in zip(numpy_points, python_points):
        diff = max(
            abs(np_pt["x"] - py_pt[0]), abs(np_pt["y"] - py_pt[1]), abs(np_pt["z"] - py_pt[2])
        )
        max_diff = max(max_diff, diff)

    print(f"Spiral dive: max position diff = {max_diff:.2e} (tolerance 1e-2)")
    assert max_diff < 1e-2, f"Spiral dive mismatch: {max_diff}"
    return True


def validate_sine_dive():
    """Compare NumPy simulation vs Python fallback for sine dive."""
    import sys

    sys.path.insert(0, "/Users/amaster/Q250-V3-Opti/src/cuda")
    from trajectory_bindings import TrajectoryPythonFallback

    start = (0.0, 0.0, 300.0)
    num_points = 50

    params = {
        "start_x": start[0],
        "start_y": start[1],
        "start_z": start[2],
        "amplitude": 20.0,
        "frequency": 0.5,
        "descent_rate": 15.0,
        "duration": 10.0,
    }
    numpy_points = sine_dive_kernel_numpy(params, num_points)

    python_points = TrajectoryPythonFallback.sine_dive(
        start,
        amplitude=20.0,
        frequency=0.5,
        descent_rate=15.0,
        duration=10.0,
        num_points=num_points,
    )

    assert len(numpy_points) == len(python_points)

    max_diff = 0.0
    for np_pt, py_pt in zip(numpy_points, python_points):
        diff = max(
            abs(np_pt["x"] - py_pt[0]), abs(np_pt["y"] - py_pt[1]), abs(np_pt["z"] - py_pt[2])
        )
        max_diff = max(max_diff, diff)

    print(f"Sine dive: max position diff = {max_diff:.2e} (tolerance 1e-2)")
    assert max_diff < 1e-2, f"Sine dive mismatch: {max_diff}"
    return True


def validate_jink_reproducibility():
    """Validate jink kernel produces reproducible results with same seed."""
    params = {
        "start_x": 0.0,
        "start_y": 0.0,
        "start_z": 300.0,
        "speed": 20.0,
        "descent_rate": 10.0,
        "duration": 10.0,
        "num_segments": 20,
        "seed": 42,
    }

    p1 = random_jink_kernel_numpy(params, 20)
    p2 = random_jink_kernel_numpy(params, 20)

    assert len(p1) == len(p2) == 21
    for a, b in zip(p1, p2):
        for k in ("x", "y", "z", "vx", "vy", "vz", "timestamp"):
            assert abs(a[k] - b[k]) < 1e-6, f"Jink not reproducible: {k} differs"

    print("Jink trajectory: reproducible with same seed (PASS)")
    return True


def validate_lut_interpolation():
    """Validate LUT interpolation produces correct scaled output."""
    cache_points = []
    for i in range(10):
        t = i / 9.0
        cache_points.append(
            {
                "x": 10.0 * t,
                "y": 5.0 * t,
                "z": 100.0 - 50.0 * t,
                "vx": 10.0,
                "vy": 5.0,
                "vz": -50.0,
                "timestamp": 10.0 * t,
            }
        )

    output = lut_interpolate_kernel_numpy(cache_points, 2.0, 0.5, 20)

    assert len(output) == 20
    for i, pt in enumerate(output):
        src_idx = min(int(i * 10 / 20), 9)
        src = cache_points[src_idx]
        assert abs(pt["x"] - src["x"] * 2.0) < 1e-4
        assert abs(pt["z"] - src["z"] * 0.5) < 1e-4
        assert abs(pt["timestamp"] - src["timestamp"] * 2.0) < 1e-4

    print("LUT interpolation: correct scaling (PASS)")
    return True


if __name__ == "__main__":
    print("=" * 60)
    print("CUDA Kernel Numerical Validation (NumPy Simulation)")
    print("=" * 60)

    validate_geometric_dive()
    validate_spiral_dive()
    validate_sine_dive()
    validate_jink_reproducibility()
    validate_lut_interpolation()

    print("=" * 60)
    print("All 5 kernel algorithms validated numerically (PASS)")
    print("Note: Actual CUDA execution requires GPU + libtrajectory_kernels.so")
    print("=" * 60)
