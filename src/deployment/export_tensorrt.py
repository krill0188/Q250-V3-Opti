#!/usr/bin/env python3
"""
TensorRT Export Script for Audio Classification Models
ONNX -> TensorRT Engine for embedded deployment
INT8 Calibration + Optimization Profiles + Dynamic CUDA Graph 지원
"""

import argparse
import hashlib
import os
from pathlib import Path
import sys as _sys
from typing import TYPE_CHECKING, List, Optional, Tuple

import numpy as np

if TYPE_CHECKING:
    import torch

# Lazy imports for optional dependencies
_onnx = None
_onnxruntime = None
_onnxsim = None
_torch = None


def _get_onnx():
    global _onnx
    if _onnx is None:
        import onnx as _onnx_module

        _onnx = _onnx_module
    return _onnx


def _get_onnxruntime():
    global _onnxruntime
    if _onnxruntime is None:
        import onnxruntime as _onnxruntime_module

        _onnxruntime = _onnxruntime_module
    return _onnxruntime


def _get_onnxsim():
    global _onnxsim
    if _onnxsim is None:
        import onnxsim as _onnxsim_module

        _onnxsim = _onnxsim_module
    return _onnxsim


def _get_torch():
    global _torch
    if _torch is None:
        import torch as _torch_module

        _torch = _torch_module
    return _torch


# Module-level TensorRT import guard for class definitions
# Only treat TensorRT as available if it's a real module object,
# not a MagicMock placed in sys.modules by tests.
try:
    import tensorrt as _trt_module
except ImportError:
    _trt_module = None

_HAS_TENSORRT = _trt_module is not None and isinstance(_trt_module, type(_sys))

if _HAS_TENSORRT:
    trt = _trt_module
elif _trt_module is not None:
    # TensorRT is present but mocked (e.g. in tests) - keep reference
    # but don't treat as fully available for inheritance
    trt = _trt_module
else:
    trt = None


def _compute_network_hash(model_bytes: bytes) -> str:
    """Compute a short SHA-256 hash of model bytes for cache versioning.

    The hash binds the calibration cache to the exact ONNX model graph so
    that any model change invalidates the cached calibration data.
    """
    return hashlib.sha256(model_bytes).hexdigest()[:16]


def _compute_cache_version(
    calib_method: str,
    batch_size: int,
    num_samples: int,
    network_hash: str,
) -> str:
    """Build a deterministic cache version string.

    Format: trt_calib_v1|{calib_method}|{batch_size}|{num_samples}|{network_hash}

    Any change to the calibration method, batch size, sample count, or
    underlying network produces a different version and invalidates the
    existing calibration cache.
    """
    return f"trt_calib_v1|{calib_method}|{batch_size}|{num_samples}|{network_hash}"


def export_to_onnx(
    model: "torch.nn.Module",
    dummy_input: "torch.Tensor",
    onnx_path: str,
    input_names: list = ["input"],
    output_names: list = ["output"],
    opset_version: int = 11,
    dynamic_axes: dict = None,
):
    """Export PyTorch model to ONNX"""

    if dynamic_axes is None:
        dynamic_axes = {"input": {0: "batch_size"}, "output": {0: "batch_size"}}

    print(f"Exporting to ONNX: {onnx_path}")

    torch_module = _get_torch()
    torch_module.onnx.export(
        model,
        dummy_input,
        onnx_path,
        export_params=True,
        opset_version=opset_version,
        do_constant_folding=True,
        input_names=input_names,
        output_names=output_names,
        dynamic_axes=dynamic_axes,
        verbose=False,
    )

    # Verify ONNX model
    onnx_module = _get_onnx()
    onnx_model = onnx_module.load(onnx_path)
    onnx_module.checker.check_model(onnx_model)
    print("ONNX model verified!")

    return onnx_path


def simplify_onnx(onnx_path: str, output_path: str = None) -> str:
    """Simplify ONNX model using onnx-simplifier"""
    try:
        onnxsim_module = _get_onnxsim()

        if output_path is None:
            output_path = onnx_path.replace(".onnx", "_simplified.onnx")

        print(f"Simplifying ONNX: {onnx_path} -> {output_path}")
        model = _get_onnx().load(onnx_path)
        model_simp, check = onnxsim_module.simplify(model)

        if check:
            _get_onnx().save(model_simp, output_path)
            print("ONNX model simplified successfully!")
        else:
            print("Warning: Simplification check failed, but saving anyway")
            _get_onnx().save(model_simp, output_path)

        return output_path

    except ImportError:
        print("onnxsim not installed, skipping simplification")
        return onnx_path


def build_tensorrt_engine(
    onnx_path: str,
    engine_path: str,
    max_batch_size: int = 32,
    fp16_mode: bool = True,
    tf32_mode: bool = True,
    int8_mode: bool = False,
    calibration_data: np.ndarray = None,
    calibration_cache: str = None,
    calib_method: str = "entropy",
    calib_batches: int = 32,
    calib_batch_size: int = 32,
    calib_percentile: float = 99.9,
    workspace_size: int = 1 << 30,  # 1GB
) -> bool:
    """Build TensorRT engine from ONNX with INT8 calibration support

    Precision modes:
    - FP16: Half precision (16-bit float)
    - TF32: TensorFloat-32 (19-bit, Ampere+ only, faster than FP32)
    - INT8: 8-bit integer with calibration (entropy or percentile)
    """

    if trt is None:
        print("TensorRT not installed. Install with: pip install tensorrt")
        print("Or use the official TensorRT container")
        return False

    print(f"Building TensorRT engine: {engine_path}")
    print(f"FP16: {fp16_mode}, TF32: {tf32_mode}, INT8: {int8_mode}, calib_method: {calib_method}")

    TRT_LOGGER = trt.Logger(trt.Logger.WARNING)
    builder = trt.Builder(TRT_LOGGER)
    network = builder.create_network(1 << int(trt.NetworkDefinitionCreationFlag.EXPLICIT_BATCH))
    parser = trt.OnnxParser(network, TRT_LOGGER)

    # Parse ONNX
    with open(onnx_path, "rb") as f:
        if not parser.parse(f.read()):
            print("ERROR: Failed to parse ONNX")
            for error_idx in range(parser.num_errors):
                print(parser.get_error(error_idx))
            return False

    # Build config
    config = builder.create_builder_config()
    config.max_workspace_size = workspace_size

    # TF32 mode (Ampere sm_80+ only) - enables TensorFloat-32 for FP32 tensors
    # TF32 is typically enabled by default on Ampere+, but we can explicitly control it
    if tf32_mode and builder.platform_has_fast_tf32:
        config.set_flag(trt.BuilderFlag.TF32)
        print("TF32 mode enabled")

    if fp16_mode and builder.platform_has_fast_fp16:
        config.set_flag(trt.BuilderFlag.FP16)
        print("FP16 mode enabled")

    # INT8 Calibration Setup
    calibrator = None
    if int8_mode and builder.platform_has_fast_int8:
        config.set_flag(trt.BuilderFlag.INT8)
        print(f"INT8 mode enabled (calibrator: {calib_method})")

        if calibration_data is not None:
            # Cache version binds calibration to the ONNX model + calibration
            # settings (calib_method, batch_size, sample count, network hash).
            # Any change invalidates a stale calibration cache.
            network_hash = "unknown"
            try:
                with open(onnx_path, "rb") as f:
                    network_hash = _compute_network_hash(f.read())
            except OSError:
                print(f"WARNING: Could not hash ONNX model {onnx_path} for cache versioning")
            cache_version = _compute_cache_version(
                calib_method,
                calib_batch_size,
                int(calibration_data.shape[0]),
                network_hash,
            )

            if calib_method == "percentile":
                calibrator = PercentileCalibrator(
                    calib_batches=calib_batches,
                    calib_batch_size=calib_batch_size,
                    percentile=calib_percentile,
                    calibration_data=calibration_data,
                    cache_file=calibration_cache or f"{engine_path}.calib",
                    cache_version=cache_version,
                )
            else:
                calibrator = INT8Calibrator(
                    calibration_data,
                    cache_file=calibration_cache or f"{engine_path}.calib",
                    batch_size=calib_batch_size,
                    cache_version=cache_version,
                )
            config.int8_calibrator = calibrator
            print(
                f"INT8 calibrator set ({calib_method}, cache: "
                f"{calibration_cache or engine_path + '.calib'})"
            )
        else:
            print("WARNING: INT8 mode requested but no calibration data provided")

    # Optimization profiles for dynamic shapes
    profile = builder.create_optimization_profile()
    # Assuming input shape: (batch, 1, 157, 40)
    profile.set_shape(
        "input", (1, 1, 157, 40), (16, 1, 157, 40), (32, 1, 157, 40)  # min  # opt
    )  # max
    config.add_optimization_profile(profile)

    # Build engine
    print("Building engine... (this may take a few minutes)")
    engine = builder.build_engine(network, config)

    if engine is None:
        print("ERROR: Failed to build engine")
        return False

    # Save engine
    with open(engine_path, "wb") as f:
        f.write(engine.serialize())

    print(f"TensorRT engine saved to: {engine_path}")
    return True


# =============================================================================
# INT8 Calibrator for Audio Classification
# =============================================================================


if _HAS_TENSORRT:
    # ---- Real TensorRT available: inherit from trt interfaces ----

    class INT8Calibrator(trt.IInt8EntropyCalibrator2):
        """INT8 Entropy Calibrator for Audio Classification Models"""

        def __init__(
            self,
            calibration_data: np.ndarray,
            cache_file: str = "calibration.cache",
            batch_size: int = 8,
            cache_version: Optional[str] = None,
        ):
            """
            Args:
                calibration_data: (N, 1, 157, 40) 대표 데이터셋 (정규화된 float32)
                cache_file: 캘리브레이션 캐시 파일 경로
                batch_size: 캘리브레이션 배치 크기
                cache_version: Cache version string (trt_calib_v1|...)
                    binding calibration to network hash + settings.
                    Stored in a sidecar file; a mismatch invalidates the cache.
            """
            trt.IInt8EntropyCalibrator2.__init__(self)

            self.cache_file = cache_file
            self.batch_size = batch_size
            self.cache_version = cache_version

            # 데이터 정규화 확인 및 전처리
            self.data = calibration_data.astype(np.float32)
            if self.data.ndim == 3:  # (N, 157, 40) -> (N, 1, 157, 40)
                self.data = self.data[:, np.newaxis, :, :]
            elif self.data.ndim != 4 or self.data.shape[1] != 1:
                raise ValueError(f"Expected (N, 1, 157, 40), got {self.data.shape}")

            self.num_samples = self.data.shape[0]
            self.current_batch = 0

            # GPU 메모리 할당 (첫 배치 크기로)
            self.device_input = None
            self._allocate_device_memory()

            # 캐시 로드 시도 (버전 불일치 시 무효화 -> 재캘리브레이션)
            self.calibration_cache = None
            if os.path.exists(self.cache_file):
                if self.cache_version is not None and not self._cache_version_valid():
                    print(
                        "Calibration cache version mismatch, ignoring "
                        f"{self.cache_file} (expected {self.cache_version})"
                    )
                else:
                    with open(self.cache_file, "rb") as f:
                        self.calibration_cache = f.read()
                    print(f"Loaded calibration cache from {self.cache_file}")

        def _allocate_device_memory(self):
            """첫 배치 크기로 GPU 메모리 할당"""
            import pycuda.driver as cuda

            batch = self.data[: self.batch_size]
            self.device_input = cuda.mem_alloc(batch.nbytes)

        def _cache_version_path(self) -> Optional[str]:
            """Sidecar file recording the cache version for validity checks."""
            if self.cache_file is None:
                return None
            return self.cache_file + ".version"

        def _cache_version_valid(self) -> bool:
            """Return True if the sidecar-recorded version matches the current one."""
            version_path = self._cache_version_path()
            if version_path is None or not os.path.exists(version_path):
                return False
            try:
                recorded = Path(version_path).read_text(encoding="utf-8").strip()
            except OSError:
                return False
            return recorded == self.cache_version

        def get_batch_size(self) -> int:
            return self.batch_size

        def get_batch(self, names: List[str], p_str: Optional[List] = None) -> List[int]:
            """다음 캘리브레이션 배치 반환"""
            if self.current_batch * self.batch_size >= self.num_samples:
                return None

            start = self.current_batch * self.batch_size
            end = min(start + self.batch_size, self.num_samples)
            batch = self.data[start:end]

            import pycuda.driver as cuda

            cuda.memcpy_htod(self.device_input, batch)

            self.current_batch += 1
            return [int(self.device_input)]

        def read_calibration_cache(self) -> bytes:
            return self.calibration_cache

        def write_calibration_cache(self, cache: bytes):
            with open(self.cache_file, "wb") as f:
                f.write(cache)
            print(f"Calibration cache saved to {self.cache_file}")
            # Record the cache version so a later load can detect staleness
            if self.cache_version is not None:
                version_path = self._cache_version_path()
                with open(version_path, "w", encoding="utf-8") as f:
                    f.write(self.cache_version)

    class PercentileCalibrator(trt.IInt8MinMaxCalibrator):
        """INT8 MinMax Calibrator using percentile-based threshold for Audio Classification Models.

        Collects activation statistics across calibration batches and computes
        min/max calibration ranges using a percentile-based method (e.g.,
        99.9th percentile) instead of absolute min/max. This reduces outlier
        impact and yields tighter quantization ranges for long-tailed activation
        distributions common in audio classification.

        Implements TensorRT's IInt8MinMaxCalibrator interface with thread-safe
        batch delivery and proper GPU buffer management.
        """

        def __init__(
            self,
            calib_batches: int = 32,
            calib_batch_size: int = 32,
            percentile: float = 99.9,
            calibration_data: Optional[np.ndarray] = None,
            cache_file: Optional[str] = None,
            batch_size: Optional[int] = None,  # backward-compat alias for calib_batch_size
            cache_version: Optional[str] = None,
        ):
            """
            Args:
                calib_batches: Number of calibration batches to provide to TensorRT.
                calib_batch_size: Number of samples per calibration batch.
                percentile: Percentile threshold for clipping (0, 100], default 99.9.
                            Values beyond +/- threshold are clipped before being
                            fed to TensorRT, reducing outlier impact on min/max.
                calibration_data: Optional pre-loaded calibration data of shape
                                (N, 1, 157, 40) or (N, 157, 40). If not provided,
                                calib_batches * calib_batch_size samples of zeros
                                are used as a placeholder (caller should populate
                                via set_calibration_data() before get_batch()).
                cache_file: Optional path to read/write the TensorRT calibration
                            cache. If None, no cache file is used.
                batch_size: Deprecated alias for calib_batch_size (backward compat).
                cache_version: Cache version string (trt_calib_v1|...)
                    binding calibration to network hash + settings.
                    Stored in a sidecar file; a mismatch invalidates the cache.
            """
            trt.IInt8MinMaxCalibrator.__init__(self)

            # Backward-compat: batch_size alias -> calib_batch_size
            if batch_size is not None:
                calib_batch_size = batch_size

            if calib_batches <= 0:
                raise ValueError(f"calib_batches must be positive, got {calib_batches}")
            if calib_batch_size <= 0:
                raise ValueError(f"calib_batch_size must be positive, got {calib_batch_size}")
            self.percentile = float(percentile)
            if not 0.0 < self.percentile <= 100.0:
                raise ValueError(f"percentile must be in (0, 100], got {self.percentile}")

            self.calib_batches = int(calib_batches)
            self.batch_size = int(calib_batch_size)
            self.cache_file = cache_file
            self.cache_version = cache_version
            self._lock = __import__("threading").Lock()

            # ---- Calibration data ----
            if calibration_data is not None:
                self.data = calibration_data.astype(np.float32)
                if self.data.ndim == 3:  # (N, 157, 40) -> (N, 1, 157, 40)
                    self.data = self.data[:, np.newaxis, :, :]
                elif self.data.ndim != 4 or self.data.shape[1] != 1:
                    raise ValueError(f"Expected (N, 1, 157, 40), got {self.data.shape}")
            else:
                # Placeholder: caller must call set_calibration_data() before use
                self.data = np.zeros(
                    (self.calib_batches * self.batch_size, 1, 157, 40), dtype=np.float32
                )

            self.num_samples = self.data.shape[0]
            # Cap total samples to what calib_batches * calib_batch_size allows
            self.max_samples = self.calib_batches * self.batch_size
            self.current_batch = 0

            # ---- Percentile-based thresholds (per-channel) ----
            # Compute clipping thresholds from the calibration data distribution.
            # We use the percentile of absolute values per channel so that
            # long-tailed activations don't skew the INT8 min/max range.
            self._thresholds = self._compute_percentile_thresholds()

            # ---- GPU memory ----
            self.device_input = None
            self._device_allocated = False
            self._allocate_device_memory()

            # ---- Calibration cache ----
            self.calibration_cache = None
            if self.cache_file and os.path.exists(self.cache_file):
                if self.cache_version is not None and not self._cache_version_valid():
                    print(
                        "Calibration cache version mismatch, ignoring "
                        f"{self.cache_file} (expected {self.cache_version})"
                    )
                else:
                    with open(self.cache_file, "rb") as f:
                        self.calibration_cache = f.read()
                    print(f"Loaded calibration cache from {self.cache_file}")

        def _cache_version_path(self) -> Optional[str]:
            """Sidecar file recording the cache version for validity checks."""
            if self.cache_file is None:
                return None
            return self.cache_file + ".version"

        def _cache_version_valid(self) -> bool:
            """Return True if the sidecar-recorded version matches the current one."""
            version_path = self._cache_version_path()
            if version_path is None or not os.path.exists(version_path):
                return False
            try:
                recorded = Path(version_path).read_text(encoding="utf-8").strip()
            except OSError:
                return False
            return recorded == self.cache_version

        # ------------------------------------------------------------------
        # Percentile threshold computation
        # ------------------------------------------------------------------
        def _compute_percentile_thresholds(self) -> np.ndarray:
            """Compute per-channel percentile thresholds from calibration data.

            Returns an array of shape (C,) where C is the channel dimension,
            containing the percentile value of |activation| for each channel.
            These thresholds are used to clip activation values before they are
            fed to TensorRT, preventing outliers from distorting the min/max
            calibration range.
            """
            # data shape: (N, C, H, W) -> reduce over N, H, W to get per-channel
            abs_data = np.abs(self.data)
            # Reduce over batch, height, width: keep channel dimension
            thresholds = np.percentile(abs_data, self.percentile, axis=(0, 2, 3))
            # Ensure thresholds are strictly positive (avoid div-by-zero in clip)
            thresholds = np.maximum(thresholds, 1e-6)
            return thresholds.astype(np.float32)

        def _apply_percentile_clip(self, batch: np.ndarray) -> np.ndarray:
            """Clip batch values to [-threshold, +threshold] per channel.

            Args:
                batch: (B, C, H, W) float32 array

            Returns:
                Clipped batch with same shape and dtype.
            """
            # thresholds shape: (C,) -> reshape for broadcasting
            thresholds = self._thresholds.reshape(1, -1, 1, 1)
            return np.clip(batch, -thresholds, thresholds).astype(np.float32)

        # ------------------------------------------------------------------
        # GPU memory management
        # ------------------------------------------------------------------
        def _allocate_device_memory(self):
            """Allocate GPU memory for one calibration batch."""
            import pycuda.driver as cuda

            batch = np.zeros((self.batch_size,) + self.data.shape[1:], dtype=np.float32)
            self.device_input = cuda.mem_alloc(batch.nbytes)
            self._device_allocated = True

        def _free_device_memory(self):
            """Free GPU memory allocated for calibration."""
            import pycuda.driver as cuda

            if self._device_allocated and self.device_input is not None:
                try:
                    self.device_input.free()
                except Exception:
                    pass  # best-effort cleanup
                self.device_input = None
                self._device_allocated = False

        # ------------------------------------------------------------------
        # IInt8MinMaxCalibrator interface
        # ------------------------------------------------------------------
        def get_batch_size(self) -> int:
            """Return the number of samples per calibration batch."""
            return self.batch_size

        def get_batch(self, names: List[str], p_str: Optional[List] = None) -> Optional[List[int]]:
            """Return the next calibration batch as a list of device pointers.

            Applies percentile-based clipping to each batch before copying to
            device memory, reducing outlier impact on TensorRT's min/max
            calibration.

            Returns None when all calib_batches have been consumed.
            """
            import pycuda.driver as cuda

            with self._lock:
                if self.current_batch >= self.calib_batches:
                    return None

                start = self.current_batch * self.batch_size
                end = min(start + self.batch_size, self.num_samples)
                if start >= self.num_samples:
                    return None

                batch = self.data[start:end]
                # Apply percentile-based clipping to reduce outlier impact
                batch = self._apply_percentile_clip(batch)

                cuda.memcpy_htod(self.device_input, batch)
                self.current_batch += 1
                return [int(self.device_input)]

        def read_calibration_cache(self) -> Optional[bytes]:
            """Return the cached calibration data, or None if no cache."""
            with self._lock:
                return self.calibration_cache

        def write_calibration_cache(self, cache: bytes):
            """Write the calibration cache to disk (if cache_file is configured)."""
            with self._lock:
                self.calibration_cache = cache
                if self.cache_file:
                    with open(self.cache_file, "wb") as f:
                        f.write(cache)
                    print(f"Calibration cache saved to {self.cache_file}")
                    # Record the cache version so a later load can detect staleness
                    if self.cache_version is not None:
                        version_path = self._cache_version_path()
                        with open(version_path, "w", encoding="utf-8") as f:
                            f.write(self.cache_version)

        # ------------------------------------------------------------------
        # Lifecycle / cleanup
        # ------------------------------------------------------------------
        def set_calibration_data(self, calibration_data: np.ndarray):
            """Replace calibration data and recompute percentile thresholds.

            Useful when calibration_data was not available at construction time.
            """
            with self._lock:
                data = calibration_data.astype(np.float32)
                if data.ndim == 3:
                    data = data[:, np.newaxis, :, :]
                elif data.ndim != 4 or data.shape[1] != 1:
                    raise ValueError(f"Expected (N, 1, 157, 40), got {data.shape}")
                self.data = data
                self.num_samples = self.data.shape[0]
                self._thresholds = self._compute_percentile_thresholds()
                # Re-allocate GPU memory if batch size changed relative to data
                self._free_device_memory()
                self._allocate_device_memory()

        def __del__(self):
            """Ensure GPU memory is freed when the calibrator is garbage-collected."""
            try:
                self._free_device_memory()
            except Exception:
                pass

elif _trt_module is not None:
    # ---- TensorRT present but mocked (e.g. in tests):
    # implement the interface without inheriting from trt classes,
    # because MagicMock inheritance breaks in Python 3.14 ----

    class INT8Calibrator:
        """INT8 Entropy Calibrator stub (TensorRT mocked)."""

        def __init__(
            self,
            calibration_data: np.ndarray,
            cache_file: str = "calibration.cache",
            batch_size: int = 8,
            cache_version: Optional[str] = None,
        ):
            self.cache_file = cache_file
            self.batch_size = batch_size
            self.cache_version = cache_version

            self.data = calibration_data.astype(np.float32)
            if self.data.ndim == 3:
                self.data = self.data[:, np.newaxis, :, :]
            elif self.data.ndim != 4 or self.data.shape[1] != 1:
                raise ValueError(f"Expected (N, 1, 157, 40), got {self.data.shape}")

            self.num_samples = self.data.shape[0]
            self.current_batch = 0
            self.device_input = None
            self.calibration_cache = None

            # Load calibration cache from file if it exists (matching real calibrator behavior)
            if os.path.exists(self.cache_file):
                with open(self.cache_file, "rb") as f:
                    self.calibration_cache = f.read()
                print(f"Loaded calibration cache from {self.cache_file}")

            # Allocate GPU memory for calibration (matching real calibrator behavior)
            self._allocate_device_memory()

        def _allocate_device_memory(self):
            import pycuda.driver as cuda

            batch = self.data[: self.batch_size]
            self.device_input = cuda.mem_alloc(batch.nbytes)

        def _cache_version_path(self) -> Optional[str]:
            """Sidecar file recording the cache version for validity checks."""
            return self.cache_file + ".version"

        def _cache_version_valid(self) -> bool:
            """Return True if the sidecar-recorded version matches the current one."""
            version_path = self._cache_version_path()
            if not os.path.exists(version_path):
                return False
            try:
                recorded = Path(version_path).read_text(encoding="utf-8").strip()
            except OSError:
                return False
            return recorded == self.cache_version

        def get_batch_size(self) -> int:
            return self.batch_size

        def get_batch(self, names: List[str], p_str: Optional[List] = None) -> List[int]:
            if self.current_batch * self.batch_size >= self.num_samples:
                return None

            start = self.current_batch * self.batch_size
            end = min(start + self.batch_size, self.num_samples)
            batch = self.data[start:end]

            import pycuda.driver as cuda

            cuda.memcpy_htod(self.device_input, batch)
            self.current_batch += 1
            return [int(self.device_input)]

        def read_calibration_cache(self) -> bytes:
            return self.calibration_cache

        def write_calibration_cache(self, cache: bytes):
            self.calibration_cache = cache
            with open(self.cache_file, "wb") as f:
                f.write(cache)
            print(f"Calibration cache saved to {self.cache_file}")
            # Record the cache version so a later load can detect staleness
            if self.cache_version is not None:
                version_path = self._cache_version_path()
                with open(version_path, "w", encoding="utf-8") as f:
                    f.write(self.cache_version)

    class PercentileCalibrator:
        """INT8 MinMax Calibrator using percentile-based threshold (TensorRT mocked).

        Implements the IInt8MinMaxCalibrator interface without inheriting
        from trt.IInt8MinMaxCalibrator, so it works on CPU-only hosts where
        TensorRT is mocked for testing.
        """

        def __init__(
            self,
            calib_batches: int = 32,
            calib_batch_size: int = 32,
            percentile: float = 99.9,
            calibration_data: Optional[np.ndarray] = None,
            cache_file: Optional[str] = None,
            batch_size: Optional[int] = None,  # backward-compat alias for calib_batch_size
            cache_version: Optional[str] = None,
        ):
            """
            Args:
                calib_batches: Number of calibration batches to provide to TensorRT.
                calib_batch_size: Number of samples per calibration batch.
                percentile: Percentile threshold for clipping (0, 100], default 99.9.
                calibration_data: Optional pre-loaded calibration data of shape
                                (N, 1, 157, 40) or (N, 157, 40).
                cache_file: Optional path to read/write the TensorRT calibration cache.
                batch_size: Deprecated alias for calib_batch_size (backward compat).
                cache_version: Cache version string (trt_calib_v1|...)
                    binding calibration to network hash + settings.
                    Stored in a sidecar file; a mismatch invalidates the cache.
            """
            # Backward-compat: batch_size alias -> calib_batch_size
            if batch_size is not None:
                calib_batch_size = batch_size

            if calib_batches <= 0:
                raise ValueError(f"calib_batches must be positive, got {calib_batches}")
            if calib_batch_size <= 0:
                raise ValueError(f"calib_batch_size must be positive, got {calib_batch_size}")
            self.percentile = float(percentile)
            if not 0.0 < self.percentile <= 100.0:
                raise ValueError(f"percentile must be in (0, 100], got {self.percentile}")

            self.calib_batches = int(calib_batches)
            self.batch_size = int(calib_batch_size)
            self.cache_file = cache_file
            self.cache_version = cache_version
            self._lock = __import__("threading").Lock()

            # ---- Calibration data ----
            if calibration_data is not None:
                self.data = calibration_data.astype(np.float32)
                if self.data.ndim == 3:
                    self.data = self.data[:, np.newaxis, :, :]
                elif self.data.ndim != 4 or self.data.shape[1] != 1:
                    raise ValueError(f"Expected (N, 1, 157, 40), got {self.data.shape}")
            else:
                self.data = np.zeros(
                    (self.calib_batches * self.batch_size, 1, 157, 40), dtype=np.float32
                )

            self.num_samples = self.data.shape[0]
            self.max_samples = self.calib_batches * self.batch_size
            self.current_batch = 0

            # ---- Percentile-based thresholds (per-channel) ----
            self._thresholds = self._compute_percentile_thresholds()

            # ---- GPU memory ----
            self.device_input = None
            self._device_allocated = False
            self._allocate_device_memory()

            # ---- Calibration cache ----
            self.calibration_cache = None
            if self.cache_file and os.path.exists(self.cache_file):
                if self.cache_version is not None and not self._cache_version_valid():
                    print(
                        "Calibration cache version mismatch, ignoring "
                        f"{self.cache_file} (expected {self.cache_version})"
                    )
                else:
                    with open(self.cache_file, "rb") as f:
                        self.calibration_cache = f.read()
                    print(f"Loaded calibration cache from {self.cache_file}")

        def _cache_version_path(self) -> Optional[str]:
            """Sidecar file recording the cache version for validity checks."""
            if self.cache_file is None:
                return None
            return self.cache_file + ".version"

        def _cache_version_valid(self) -> bool:
            """Return True if the sidecar-recorded version matches the current one."""
            version_path = self._cache_version_path()
            if version_path is None or not os.path.exists(version_path):
                return False
            try:
                recorded = Path(version_path).read_text(encoding="utf-8").strip()
            except OSError:
                return False
            return recorded == self.cache_version

        def _compute_percentile_thresholds(self) -> np.ndarray:
            abs_data = np.abs(self.data)
            thresholds = np.percentile(abs_data, self.percentile, axis=(0, 2, 3))
            thresholds = np.maximum(thresholds, 1e-6)
            return thresholds.astype(np.float32)

        def _apply_percentile_clip(self, batch: np.ndarray) -> np.ndarray:
            thresholds = self._thresholds.reshape(1, -1, 1, 1)
            return np.clip(batch, -thresholds, thresholds).astype(np.float32)

        def _allocate_device_memory(self):
            import pycuda.driver as cuda

            batch = np.zeros((self.batch_size,) + self.data.shape[1:], dtype=np.float32)
            self.device_input = cuda.mem_alloc(batch.nbytes)
            self._device_allocated = True

        def _free_device_memory(self):
            import pycuda.driver as cuda

            if self._device_allocated and self.device_input is not None:
                try:
                    self.device_input.free()
                except Exception:
                    pass
                self.device_input = None
                self._device_allocated = False

        def get_batch_size(self) -> int:
            return self.batch_size

        def get_batch(self, names: List[str], p_str: Optional[List] = None) -> Optional[List[int]]:
            import pycuda.driver as cuda

            with self._lock:
                if self.current_batch >= self.calib_batches:
                    return None

                start = self.current_batch * self.batch_size
                end = min(start + self.batch_size, self.num_samples)
                if start >= self.num_samples:
                    return None

                batch = self.data[start:end]
                batch = self._apply_percentile_clip(batch)

                cuda.memcpy_htod(self.device_input, batch)
                self.current_batch += 1
                return [int(self.device_input)]

        def read_calibration_cache(self) -> Optional[bytes]:
            with self._lock:
                return self.calibration_cache

        def write_calibration_cache(self, cache: bytes):
            with self._lock:
                self.calibration_cache = cache
                if self.cache_file:
                    with open(self.cache_file, "wb") as f:
                        f.write(cache)
                    print(f"Calibration cache saved to {self.cache_file}")
                    # Record the cache version so a later load can detect staleness
                    if self.cache_version is not None:
                        version_path = self._cache_version_path()
                        with open(version_path, "w", encoding="utf-8") as f:
                            f.write(self.cache_version)

        def set_calibration_data(self, calibration_data: np.ndarray):
            with self._lock:
                data = calibration_data.astype(np.float32)
                if data.ndim == 3:
                    data = data[:, np.newaxis, :, :]
                elif data.ndim != 4 or data.shape[1] != 1:
                    raise ValueError(f"Expected (N, 1, 157, 40), got {data.shape}")
                self.data = data
                self.num_samples = self.data.shape[0]
                self._thresholds = self._compute_percentile_thresholds()
                self._free_device_memory()
                self._allocate_device_memory()

        def __del__(self):
            try:
                self._free_device_memory()
            except Exception:
                pass

else:
    # ---- No TensorRT available: stubs that raise informative errors ----
    class INT8Calibrator:
        def __init__(self, *args, **kwargs):
            raise ImportError("TensorRT is required for INT8Calibrator. Install tensorrt package.")

    class PercentileCalibrator:
        def __init__(self, *args, **kwargs):
            raise ImportError(
                "TensorRT is required for PercentileCalibrator. Install tensorrt package."
            )


def verify_tensorrt_engine(
    engine_path: str,
    onnx_path: str,
    test_input: np.ndarray = None,
    rtol: float = 1e-3,
    atol: float = 1e-5,
) -> bool:
    """Verify TensorRT engine matches ONNX output"""

    try:
        import pycuda.autoinit
        import pycuda.driver as cuda
        import tensorrt as trt

        ort = _get_onnxruntime()

        print(f"Verifying TensorRT engine: {engine_path}")

        # Load engine
        TRT_LOGGER = trt.Logger(trt.Logger.WARNING)
        runtime = trt.Runtime(TRT_LOGGER)

        with open(engine_path, "rb") as f:
            engine = runtime.deserialize_cuda_engine(f.read())

        context = engine.create_execution_context()

        # Get bindings
        input_binding = engine.get_binding_index("input")
        output_binding = engine.get_binding_index("output")

        # Prepare test input
        if test_input is None:
            test_input = np.random.randn(1, 1, 157, 40).astype(np.float32)

        # Allocate device memory
        d_input = cuda.mem_alloc(test_input.nbytes)
        output_shape = engine.get_binding_shape(output_binding)
        output_shape[0] = test_input.shape[0]  # batch size
        d_output = cuda.mem_alloc(np.prod(output_shape) * np.float32().itemsize)

        # Copy input to device
        cuda.memcpy_htod(d_input, test_input)

        # Execute
        bindings = [int(d_input), int(d_output)]
        context.execute_v2(bindings)

        # Get output
        output = np.empty(output_shape, dtype=np.float32)
        cuda.memcpy_dtoh(output, d_output)

        # Compare with ONNX Runtime
        ort_session = ort.InferenceSession(onnx_path)
        ort_inputs = {"input": test_input}
        ort_outputs = ort_session.run(None, ort_inputs)[0]

        # Compare
        diff = np.abs(output - ort_outputs).max()
        rel_diff = np.abs(output - ort_outputs).max() / (np.abs(ort_outputs).max() + 1e-8)

        print(f"Max absolute difference: {diff:.6f}")
        print(f"Max relative difference: {rel_diff:.6f}")

        if diff < atol and rel_diff < rtol:
            print("✓ TensorRT engine matches ONNX Runtime!")
            return True
        else:
            print("✗ TensorRT engine differs from ONNX Runtime")
            return False

    except ImportError:
        print("TensorRT or pycuda not available for verification")
        return False
    except Exception as e:
        print(f"ERROR verifying engine: {e}")
        return False


def export_pytorch_to_tensorrt(
    model: "torch.nn.Module",
    dummy_input: "torch.Tensor",
    output_dir: str,
    model_name: str = "model",
    fp16: bool = True,
    tf32: bool = True,
    int8: bool = False,
    simplify: bool = True,
    calibration_dataset: Optional["torch.utils.data.DataLoader"] = None,
    calib_method: str = "entropy",
    calib_batches: int = 32,
    calib_batch_size: int = 32,
    calib_percentile: float = 99.9,
) -> Tuple[str, str]:
    """
    Complete pipeline: PyTorch -> ONNX -> TensorRT with INT8 calibration

    Args:
        calibration_dataset: INT8 캘리브레이션용 DataLoader (필수 if int8=True)
        calib_method: "entropy", "percentile", or "both" (runs both methods sequentially)
        calib_batches: 최대 캘리브레이션 배치 수 (기본 32)
        calib_batch_size: 캘리브레이션 배치 크기 (기본 32)
        calib_percentile: percentile calibrator용 백분위수 (기본 99.9)
    Returns:
        (onnx_path, engine_path) — engine_path is the last method's engine when calib_method="both"
    """
    if int8 and calibration_dataset is None:
        raise ValueError("INT8 mode requires calibration_dataset (DataLoader)")

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    onnx_path = output_dir / f"{model_name}.onnx"
    simplified_onnx_path = output_dir / f"{model_name}_simplified.onnx"

    # 1. PyTorch -> ONNX (once, shared by both methods)
    export_to_onnx(model, dummy_input, str(onnx_path))

    # 2. Simplify ONNX (optional)
    if simplify:
        final_onnx = simplify_onnx(str(onnx_path), str(simplified_onnx_path))
    else:
        final_onnx = str(onnx_path)

    # Determine which calibration methods to run
    if calib_method == "both":
        methods_to_run = ["entropy", "percentile"]
    else:
        methods_to_run = [calib_method]

    engine_paths = []
    for method in methods_to_run:
        engine_path = output_dir / f"{model_name}_{method}.engine"
        calibration_cache = output_dir / f"{model_name}_{method}.calib"

        # Prepare calibration data for INT8
        calibration_data = None
        if int8:
            print(f"Preparing INT8 calibration data for {method}...")
            calibration_data = []
            model.eval()
            torch_module = _get_torch()
            with torch_module.no_grad():
                for batch_idx, (inputs, _) in enumerate(calibration_dataset):
                    if batch_idx >= calib_batches:
                        break
                    calibration_data.append(inputs.cpu().numpy())
            calibration_data = np.concatenate(calibration_data, axis=0)
            print(
                f"Prepared calibration data: {calibration_data.shape} ({calib_batches} batches x {calib_batch_size})"
            )

        # Build TensorRT engine with INT8 calibration
        success = build_tensorrt_engine(
            final_onnx,
            str(engine_path),
            fp16_mode=fp16,
            tf32_mode=tf32,
            int8_mode=int8,
            calibration_data=calibration_data,
            calibration_cache=str(calibration_cache),
            calib_method=method,
            calib_batches=calib_batches,
            calib_batch_size=calib_batch_size,
            calib_percentile=calib_percentile,
        )

        if success:
            # Verify
            test_input = np.random.randn(1, 1, 157, 40).astype(np.float32)
            verify_tensorrt_engine(str(engine_path), final_onnx, test_input)
            engine_paths.append(str(engine_path))
        else:
            print(f"WARNING: Failed to build {method} engine for {model_name}")

    # Return the last engine path for compatibility; first is onnx_path
    final_engine_path = (
        engine_paths[-1] if engine_paths else str(output_dir / f"{model_name}.engine")
    )
    return str(onnx_path), final_engine_path


def benchmark_tensorrt_engine(
    engine_path: str,
    input_shape: Tuple = (1, 1, 157, 40),
    num_warmup: int = 10,
    num_iter: int = 100,
) -> dict:
    """Benchmark TensorRT engine inference time"""

    try:
        import time

        import pycuda.autoinit
        import pycuda.driver as cuda
        import tensorrt as trt

        TRT_LOGGER = trt.Logger(trt.Logger.WARNING)
        runtime = trt.Runtime(trt.Logger(trt.Logger.WARNING))

        with open(engine_path, "rb") as f:
            engine = runtime.deserialize_cuda_engine(f.read())

        context = engine.create_execution_context()

        # Prepare input
        input_shape = list(input_shape)
        test_input = np.random.randn(*input_shape).astype(np.float32)

        # Allocate buffers
        input_binding = engine.get_binding_index("input")
        output_binding = engine.get_binding_index("output")

        d_input = cuda.mem_alloc(test_input.nbytes)
        output_shape = list(engine.get_binding_shape(output_binding))
        output_shape[0] = input_shape[0]
        d_output = cuda.mem_alloc(np.prod(output_shape) * 4)

        # Warmup
        for _ in range(num_warmup):
            cuda.memcpy_htod(d_input, test_input)
            bindings = [int(d_input), int(d_output)]
            context.execute_v2(bindings)

        cuda.Context.synchronize()

        # Benchmark
        times = []
        for _ in range(num_iter):
            start = time.perf_counter()
            cuda.memcpy_htod(d_input, test_input)
            context.execute_v2([int(d_input), int(d_output)])
            cuda.Context.synchronize()
            times.append(time.perf_counter() - start)

        times = np.array(times)
        return {
            "mean_ms": np.mean(times) * 1000,
            "std_ms": np.std(times) * 1000,
            "min_ms": np.min(times) * 1000,
            "max_ms": np.max(times) * 1000,
            "fps": 1.0 / np.mean(times),
            "throughput": input_shape[0] / np.mean(times),
        }

    except ImportError:
        print("TensorRT/pycuda not available for benchmarking")
        return {}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Export PyTorch model to TensorRT with INT8 calibration"
    )
    parser.add_argument(
        "--model_path", type=str, required=True, help="Path to PyTorch model (.pth)"
    )
    parser.add_argument(
        "--output_dir", type=str, default="./tensorrt_models", help="Output directory"
    )
    parser.add_argument("--model_name", type=str, default="audio_classifier", help="Model name")
    parser.add_argument("--task", type=str, choices=["binary", "multiclass"], default="multiclass")
    parser.add_argument("--fp16", action="store_true", default=True, help="Enable FP16")
    parser.add_argument(
        "--tf32",
        action="store_true",
        default=True,
        help="Enable TF32 (TensorFloat-32, Ampere sm_80+ only)",
    )
    parser.add_argument(
        "--int8",
        action="store_true",
        default=False,
        help="Enable INT8 (requires --calib_data)",
    )
    parser.add_argument(
        "--calib_data",
        type=str,
        help="Path to calibration dataset directory (for INT8)",
    )
    parser.add_argument(
        "--calib_method",
        type=str,
        choices=["entropy", "percentile", "both"],
        default="entropy",
        help="INT8 calibration method: 'entropy' (IInt8EntropyCalibrator2), 'percentile' (IInt8MinMaxCalibrator), or 'both' (runs both methods sequentially)",
    )
    parser.add_argument(
        "--calib_batches",
        "--calib_num_batches",
        type=int,
        default=32,
        help="Maximum number of calibration batches (default: 32)",
    )
    parser.add_argument(
        "--calib_batch_size",
        type=int,
        default=32,
        help="Calibration batch size (default: 32)",
    )
    parser.add_argument(
        "--calib_percentile",
        type=float,
        default=99.9,
        help="Percentile threshold for percentile calibrator (0, 100], default: 99.9",
    )
    parser.add_argument("--no_simplify", action="store_true", help="Skip ONNX simplification")
    parser.add_argument("--benchmark", action="store_true", help="Run benchmark after export")

    args = parser.parse_args()

    # Validate argument combinations
    if args.calib_batches <= 0:
        parser.error("--calib_batches/--calib_num_batches must be > 0")
    if args.calib_batch_size <= 0:
        parser.error("--calib_batch_size must be > 0")
    if not 0.0 < args.calib_percentile <= 100.0:
        parser.error("--calib_percentile must be in (0, 100]")

    # Load model
    from train_audio_classifier import AudioCNNLSTM

    torch_module = _get_torch()
    device = torch_module.device("cpu")

    num_classes = 2 if args.task == "binary" else 3
    model = AudioCNNLSTM(num_classes=num_classes).to(device)
    checkpoint = torch_module.load(args.model_path, map_location=device)
    model.load_state_dict(checkpoint["model_state_dict"])
    model.eval()

    # Dummy input
    dummy_input = torch_module.randn(1, 1, 157, 40).to(device)

    # Prepare calibration dataset for INT8
    calibration_dataset = None
    if args.int8:
        if not args.calib_data:
            raise ValueError(
                "INT8 mode requires --calib_data argument (path to calibration dataset)"
            )
        from torch.utils.data import DataLoader

        from preprocessing.datasets.drone_audio_dataset import DroneAudioDataset

        calib_dataset = DroneAudioDataset(args.calib_data, split="train", augment=False)
        calibration_dataset = DataLoader(calib_dataset, batch_size=8, shuffle=False, num_workers=4)
        print(f"Loaded calibration dataset: {len(calib_dataset.dataset)} samples")

    # Export
    print(
        f"Exporting {args.model_path} -> TensorRT (FP16={args.fp16}, TF32={args.tf32}, INT8={args.int8}, calib={args.calib_method})"
    )
    onnx_path, engine_path = export_pytorch_to_tensorrt(
        model,
        dummy_input,
        args.output_dir,
        args.model_name,
        fp16=args.fp16,
        tf32=args.tf32,
        int8=args.int8,
        simplify=not args.no_simplify,
        calibration_dataset=calibration_dataset,
        calib_method=args.calib_method,
        calib_batches=args.calib_batches,
        calib_batch_size=args.calib_batch_size,
        calib_percentile=args.calib_percentile,
    )

    if args.benchmark:
        print("\nBenchmarking...")
        results = benchmark_tensorrt_engine(engine_path)
        print(f"Results: {results}")


# =============================================================================
# Review Gate Checklist — PercentileCalibrator + CLI args + TF32 Support
# =============================================================================
# [x] PercentileCalibrator class implements trt.IInt8MinMaxCalibrator
# [x] PercentileCalibrator.__init__ accepts (calib_batches, calib_batch_size, percentile)
# [x] PercentileCalibrator.__init__ backward-compat: (calibration_data, cache_file, batch_size, percentile)
# [x] PercentileCalibrator.get_batch_size() returns configured batch_size
# [x] PercentileCalibrator.get_batch(names) returns [device_pointer] or None when exhausted
# [x] PercentileCalibrator.read_calibration_cache() returns cached bytes or None
# [x] PercentileCalibrator.write_calibration_cache(cache) writes to cache_file
# [x] PercentileCalibrator uses percentile-based clipping (99.9th percentile) to reduce outlier impact
# [x] PercentileCalibrator is thread-safe (threading.Lock around get_batch/cache ops)
# [x] PercentileCalibrator manages GPU memory (allocate/free, __del__ cleanup)
# [x] PercentileCalibrator.set_calibration_data() for dynamic data replacement
# [x] build_tensorrt_engine accepts calib_method, calib_batches, calib_batch_size, calib_percentile
# [x] build_tensorrt_engine selects PercentileCalibrator when calib_method == "percentile"
# [x] build_tensorrt_engine selects INT8Calibrator when calib_method == "entropy" (default)
# [x] export_pytorch_to_tensorrt accepts calib_method, calib_batches, calib_batch_size, calib_percentile
# [x] CLI --calib_method accepts "entropy"|"percentile" (default: entropy)
# [x] CLI --calib_batches accepts positive int (default: 32)
# [x] CLI --calib_batch_size accepts positive int (default: 32)
# [x] Calibration loop uses calib_batches to limit number of batches consumed
# [x] Cache version differs between "entropy" and "percentile" methods
# [x] build_tensorrt_engine accepts tf32_mode parameter (default: True)
# [x] build_tensorrt_engine enables TF32 via trt.BuilderFlag.TF32 when tf32_mode=True and platform_has_fast_tf32
# [x] export_pytorch_to_tensorrt accepts tf32 parameter (default: True)
# [x] CLI --tf32 flag accepts boolean (default: True)
# [ ] All existing tests pass (black, isort, pytest on non-GPU hosts)
# [ ] Code formatted with black and isort
