#!/usr/bin/env python3
"""
Generate and validate native INT8 .calib cache for Track B models.

This script:
1. Loads calibration data (1024 samples, shape: 1024x1x157x40)
2. Loads binary and multiclass audio classifier models
3. Exports models to ONNX
4. Builds TensorRT engines with INT8 calibration (entropy + percentile)
5. Generates .calib cache files
6. Validates cache loads correctly
7. Compares INT8 vs FP16/FP32 outputs for accuracy verification

Usage:
    python generate_int8_calib_cache.py --model binary --calib_method entropy
    python generate_int8_calib_cache.py --model multiclass --calib_method percentile
    python generate_int8_calib_cache.py --model both --calib_method both
"""

import argparse
import json
import os
from pathlib import Path
import sys

import numpy as np
import torch
import torch.nn as nn

# Add deployment module to path
sys.path.insert(0, str(Path(__file__).parent / "deployment"))

# Try importing TensorRT
try:
    import pycuda.autoinit
    import pycuda.driver as cuda
    import tensorrt as trt

    HAS_TENSORRT = True
except ImportError:
    HAS_TENSORRT = False
    trt = None
    cuda = None

try:
    import onnx
    import onnxruntime as ort

    HAS_ONNX = True
except ImportError:
    HAS_ONNX = False

# Import calibrators from export_tensorrt
import sys

sys.path.insert(
    0, str(Path(__file__).parent / "handoff_package" / "deploy_package" / "src" / "deployment")
)
from export_tensorrt import (
    INT8Calibrator,
    PercentileCalibrator,
    build_tensorrt_engine,
    export_pytorch_to_tensorrt,
    export_to_onnx,
    verify_tensorrt_engine,
)


# Model definition (must match train_audio_classifier.py)
class AudioCNNLSTM(nn.Module):
    def __init__(self, num_classes, input_channels=1, hidden_dim=128, num_layers=2):
        super().__init__()

        # CNN Feature Extractor
        self.cnn = nn.Sequential(
            nn.Conv2d(input_channels, 32, kernel_size=(3, 3), padding=1),
            nn.BatchNorm2d(32),
            nn.ReLU(),
            nn.MaxPool2d((2, 2)),
            nn.Conv2d(32, 64, kernel_size=(3, 3), padding=1),
            nn.BatchNorm2d(64),
            nn.ReLU(),
            nn.MaxPool2d((2, 2)),
            nn.Conv2d(64, 128, kernel_size=(3, 3), padding=1),
            nn.BatchNorm2d(128),
            nn.ReLU(),
            nn.AdaptiveAvgPool2d((1, 1)),
        )

        # LSTM for temporal modeling
        self.lstm = nn.LSTM(
            input_size=128,
            hidden_size=hidden_dim,
            num_layers=num_layers,
            batch_first=True,
            bidirectional=True,
            dropout=0.3 if num_layers > 1 else 0,
        )

        # Classifier
        self.classifier = nn.Sequential(
            nn.Linear(hidden_dim * 2, 256),
            nn.ReLU(),
            nn.Dropout(0.5),
            nn.Linear(256, num_classes),
        )

    def forward(self, x):
        batch_size = x.size(0)
        x = self.cnn(x)
        x = x.squeeze(-1).squeeze(-1)
        x = x.unsqueeze(1)
        lstm_out, _ = self.lstm(x)
        x = lstm_out.squeeze(1)
        x = self.classifier(x)
        return x


def load_model(checkpoint_path, num_classes, device):
    """Load PyTorch model from checkpoint."""
    model = AudioCNNLSTM(num_classes=num_classes).to(device)
    checkpoint = torch.load(checkpoint_path, map_location=device)
    model.load_state_dict(checkpoint["model_state_dict"])
    model.eval()
    return model


def load_calibration_data(calib_data_path):
    """Load calibration data from .npy file."""
    data = np.load(calib_data_path)
    metadata_path = calib_data_path.replace("calibration_data.npy", "calibration_metadata.json")
    if os.path.exists(metadata_path):
        with open(metadata_path, "r") as f:
            metadata = json.load(f)
    else:
        metadata = {}
    return data, metadata


def run_calibration(
    model_name,
    model,
    dummy_input,
    calibration_data,
    calib_method,
    output_dir,
    calib_batches=32,
    calib_batch_size=32,
    calib_percentile=99.9,
):
    """Run INT8 calibration and generate .calib cache."""
    print(f"\n{'='*60}")
    print(f"Running {calib_method} calibration for {model_name}")
    print(f"{'='*60}")

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    onnx_path = output_dir / f"{model_name}.onnx"
    engine_path = output_dir / f"{model_name}_{calib_method}.engine"
    calib_cache_path = output_dir / f"{model_name}_{calib_method}.calib"

    # Export to ONNX
    print(f"Exporting to ONNX: {onnx_path}")
    export_to_onnx(model, dummy_input, str(onnx_path))

    # Build TensorRT engine with INT8 calibration
    print(f"Building TensorRT engine with {calib_method} calibration...")
    success = build_tensorrt_engine(
        onnx_path=str(onnx_path),
        engine_path=str(engine_path),
        fp16_mode=False,  # Pure INT8 for calibration
        int8_mode=True,
        calibration_data=calibration_data,
        calibration_cache=str(calib_cache_path),
        calib_method=calib_method,
        calib_batches=calib_batches,
        calib_batch_size=calib_batch_size,
        calib_percentile=calib_percentile,
        workspace_size=1 << 30,
    )

    if not success:
        print(f"ERROR: Failed to build {calib_method} engine for {model_name}")
        return False, None, None

    print(f"Engine saved to: {engine_path}")
    print(f"Calibration cache saved to: {calib_cache_path}")

    # Verify cache exists and is readable
    if calib_cache_path.exists():
        cache_size = calib_cache_path.stat().st_size
        print(f"Cache file size: {cache_size} bytes")
        with open(calib_cache_path, "rb") as f:
            cache_data = f.read()
        print(f"Cache loaded successfully ({len(cache_data)} bytes)")
    else:
        print(f"WARNING: Cache file not found at {calib_cache_path}")
        return False, None, None

    return True, str(engine_path), str(calib_cache_path)


def validate_cache_loading(model_name, calib_method, calibration_data, cache_path, output_dir):
    """Validate that the calibration cache can be loaded and reused."""
    print(f"\n{'='*60}")
    print(f"Validating cache loading for {model_name} ({calib_method})")
    print(f"{'='*60}")

    output_dir = Path(output_dir)
    onnx_path = output_dir / f"{model_name}.onnx"
    engine_path = output_dir / f"{model_name}_{calib_method}_cached.engine"

    # Try to build engine again with existing cache
    print(f"Building engine with existing cache: {cache_path}")
    success = build_tensorrt_engine(
        onnx_path=str(onnx_path),
        engine_path=str(engine_path),
        fp16_mode=False,
        int8_mode=True,
        calibration_data=calibration_data,
        calibration_cache=cache_path,
        calib_method=calib_method,
        calib_batches=32,
        calib_batch_size=32,
        calib_percentile=99.9,
    )

    if success:
        print(f"✓ Cache loaded successfully, engine rebuilt: {engine_path}")
        return True, str(engine_path)
    else:
        print(f"✗ Failed to load cache and rebuild engine")
        return False, None


def compare_int8_fp16_outputs(model_name, calib_method, output_dir, num_test_samples=10):
    """Compare INT8 engine outputs with FP16 reference."""
    print(f"\n{'='*60}")
    print(f"Comparing INT8 vs FP16 outputs for {model_name} ({calib_method})")
    print(f"{'='*60}")

    output_dir = Path(output_dir)
    int8_engine_path = output_dir / f"{model_name}_{calib_method}.engine"
    fp16_engine_path = output_dir / f"{model_name}_fp16.engine"
    onnx_path = output_dir / f"{model_name}.onnx"

    if not int8_engine_path.exists():
        print(f"INT8 engine not found: {int8_engine_path}")
        return False, None

    if not fp16_engine_path.exists():
        print(f"FP16 engine not found, building: {fp16_engine_path}")
        success = build_tensorrt_engine(
            onnx_path=str(onnx_path),
            engine_path=str(fp16_engine_path),
            fp16_mode=True,
            int8_mode=False,
            workspace_size=1 << 30,
        )
        if not success:
            print("Failed to build FP16 engine")
            return False, None

    # Run inference comparison
    try:
        import pycuda.driver as cuda
        import tensorrt as trt

        TRT_LOGGER = trt.Logger(trt.Logger.WARNING)

        # Load engines
        runtime = trt.Runtime(TRT_LOGGER)
        with open(int8_engine_path, "rb") as f:
            int8_engine = runtime.deserialize_cuda_engine(f.read())
        with open(fp16_engine_path, "rb") as f:
            fp16_engine = runtime.deserialize_cuda_engine(f.read())

        int8_context = int8_engine.create_execution_context()
        fp16_context = fp16_engine.create_execution_context()

        input_binding = int8_engine.get_binding_index("input")
        output_binding = int8_engine.get_binding_index("output")

        agreements = []
        max_diffs = []
        rel_diffs = []

        for i in range(num_test_samples):
            test_input = np.random.randn(1, 1, 157, 40).astype(np.float32)

            # INT8 inference
            d_input = cuda.mem_alloc(test_input.nbytes)
            output_shape = list(int8_engine.get_binding_shape(output_binding))
            output_shape[0] = test_input.shape[0]
            d_output_int8 = cuda.mem_alloc(np.prod(output_shape) * np.float32().itemsize)
            cuda.memcpy_htod(d_input, test_input)
            int8_context.execute_v2([int(d_input), int(d_output_int8)])
            int8_output = np.empty(output_shape, dtype=np.float32)
            cuda.memcpy_dtoh(int8_output, d_output_int8)

            # FP16 inference
            d_output_fp16 = cuda.mem_alloc(np.prod(output_shape) * np.float32().itemsize)
            cuda.memcpy_htod(d_input, test_input)
            fp16_context.execute_v2([int(d_input), int(d_output_fp16)])
            fp16_output = np.empty(output_shape, dtype=np.float32)
            cuda.memcpy_dtoh(fp16_output, d_output_fp16)

            # Compare
            int8_pred = np.argmax(int8_output, axis=1)
            fp16_pred = np.argmax(fp16_output, axis=1)
            agreement = np.mean(int8_pred == fp16_pred)
            agreements.append(agreement)

            diff = np.abs(int8_output - fp16_output).max()
            rel_diff = diff / (np.abs(fp16_output).max() + 1e-8)
            max_diffs.append(diff)
            rel_diffs.append(rel_diff)

            d_input.free()
            d_output_int8.free()
            d_output_fp16.free()

        mean_agreement = np.mean(agreements)
        mean_max_diff = np.mean(max_diffs)
        mean_rel_diff = np.mean(rel_diffs)

        print(f"Top-1 Agreement: {mean_agreement:.4%}")
        print(f"Max Absolute Difference: {mean_max_diff:.6f}")
        print(f"Max Relative Difference: {mean_rel_diff:.6f}")

        # Check tolerance (< 1% top-1 drop = > 99% agreement)
        if mean_agreement >= 0.99:
            print(f"✓ PASS: INT8 accuracy within tolerance (>= 99% agreement)")
            return True, {
                "agreement": mean_agreement,
                "max_diff": mean_max_diff,
                "rel_diff": mean_rel_diff,
            }
        else:
            print(f"✗ FAIL: INT8 accuracy below tolerance ({mean_agreement:.4%} < 99%)")
            return False, {
                "agreement": mean_agreement,
                "max_diff": mean_max_diff,
                "rel_diff": mean_rel_diff,
            }

    except Exception as e:
        print(f"Error during comparison: {e}")
        return False, None


def main():
    parser = argparse.ArgumentParser(
        description="Generate and validate native INT8 .calib cache for Track B models"
    )
    parser.add_argument(
        "--model",
        type=str,
        choices=["binary", "multiclass", "both"],
        default="both",
        help="Model to calibrate (default: both)",
    )
    parser.add_argument(
        "--calib_method",
        type=str,
        choices=["entropy", "percentile", "both"],
        default="both",
        help="Calibration method (default: both)",
    )
    parser.add_argument(
        "--calib_data",
        type=str,
        default="calibration_data/calibration_data.npy",
        help="Path to calibration data .npy file",
    )
    parser.add_argument(
        "--output_dir",
        type=str,
        default="tensorrt_models",
        help="Output directory for engines and caches",
    )
    parser.add_argument(
        "--calib_batches",
        "--calib_num_batches",
        type=int,
        default=32,
        help="Number of calibration batches",
    )
    parser.add_argument(
        "--calib_batch_size",
        type=int,
        default=32,
        help="Calibration batch size",
    )
    parser.add_argument(
        "--calib_percentile",
        type=float,
        default=99.9,
        help="Percentile for percentile calibrator",
    )
    parser.add_argument(
        "--validate_only",
        action="store_true",
        help="Only validate existing caches (skip calibration)",
    )
    parser.add_argument(
        "--compare_only",
        action="store_true",
        help="Only compare INT8 vs FP16 (requires existing engines)",
    )

    args = parser.parse_args()

    # Check TensorRT availability
    if not HAS_TENSORRT and not (args.validate_only or args.compare_only):
        print("ERROR: TensorRT not available. Cannot run calibration.")
        print("This script must run on Jetson Orin (sm_87) with TensorRT installed.")
        sys.exit(1)

    # Load calibration data
    print(f"Loading calibration data from {args.calib_data}...")
    calibration_data, metadata = load_calibration_data(args.calib_data)
    print(f"Calibration data shape: {calibration_data.shape}")
    print(f"Metadata: {metadata}")

    # Determine models to process
    models = []
    base_path = Path(__file__).parent
    if args.model in ["binary", "both"]:
        models.append(
            (
                "binary",
                str(
                    base_path
                    / "handoff_package"
                    / "deploy_package"
                    / "checkpoints"
                    / "binary"
                    / "best_model.pth"
                ),
                2,
            )
        )
    if args.model in ["multiclass", "both"]:
        models.append(
            (
                "multiclass",
                str(
                    base_path
                    / "handoff_package"
                    / "deploy_package"
                    / "checkpoints"
                    / "multiclass"
                    / "best_model.pth"
                ),
                3,
            )
        )

    # Determine calibration methods
    calib_methods = []
    if args.calib_method in ["entropy", "both"]:
        calib_methods.append("entropy")
    if args.calib_method in ["percentile", "both"]:
        calib_methods.append("percentile")

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    dummy_input = torch.randn(1, 1, 157, 40)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    results = {}

    if args.compare_only:
        # Just compare existing engines
        for model_name, _, num_classes in models:
            for calib_method in calib_methods:
                success, metrics = compare_int8_fp16_outputs(model_name, calib_method, output_dir)
                results[f"{model_name}_{calib_method}"] = {
                    "comparison": success,
                    "metrics": metrics,
                }
    else:
        # Run calibration and validation
        for model_name, checkpoint_path, num_classes in models:
            if not Path(checkpoint_path).exists():
                print(f"Checkpoint not found: {checkpoint_path}")
                continue

            print(f"\n{'#'*60}")
            print(f"Processing {model_name} model ({num_classes} classes)")
            print(f"{'#'*60}")

            model = load_model(checkpoint_path, num_classes, device)

            for calib_method in calib_methods:
                if args.validate_only:
                    # Just validate existing cache
                    cache_path = output_dir / f"{model_name}_{calib_method}.calib"
                    if cache_path.exists():
                        success, engine_path = validate_cache_loading(
                            model_name, calib_method, calibration_data, str(cache_path), output_dir
                        )
                        results[f"{model_name}_{calib_method}"] = {
                            "cache_validation": success,
                            "engine_path": engine_path,
                        }
                    else:
                        print(f"Cache not found: {cache_path}")
                        results[f"{model_name}_{calib_method}"] = {
                            "cache_validation": False,
                            "error": "Cache not found",
                        }
                else:
                    # Run full calibration
                    success, engine_path, cache_path = run_calibration(
                        model_name,
                        model,
                        dummy_input,
                        calibration_data,
                        calib_method,
                        output_dir,
                        args.calib_batches,
                        args.calib_batch_size,
                        args.calib_percentile,
                    )

                    if success:
                        # Validate cache loading
                        cache_valid, cached_engine = validate_cache_loading(
                            model_name, calib_method, calibration_data, cache_path, output_dir
                        )

                        # Compare with FP16
                        comparison_ok, metrics = compare_int8_fp16_outputs(
                            model_name, calib_method, output_dir
                        )

                        results[f"{model_name}_{calib_method}"] = {
                            "calibration": success,
                            "engine_path": engine_path,
                            "cache_path": cache_path,
                            "cache_validation": cache_valid,
                            "cached_engine_path": cached_engine,
                            "comparison": comparison_ok,
                            "metrics": metrics,
                        }
                    else:
                        results[f"{model_name}_{calib_method}"] = {
                            "calibration": False,
                            "error": "Calibration failed",
                        }

    # Print summary
    print(f"\n{'='*60}")
    print("SUMMARY")
    print(f"{'='*60}")

    all_passed = True
    for key, result in results.items():
        status = []
        if "calibration" in result:
            status.append(f"Cal: {'✓' if result['calibration'] else '✗'}")
        if "cache_validation" in result:
            status.append(f"Cache: {'✓' if result['cache_validation'] else '✗'}")
        if "comparison" in result:
            status.append(f"Comp: {'✓' if result['comparison'] else '✗'}")
            if result.get("metrics"):
                m = result["metrics"]
                status.append(f"Agree: {m.get('agreement', 0):.4%}")

        status_str = " | ".join(status)
        print(f"  {key}: {status_str}")

        if "calibration" in result and not result["calibration"]:
            all_passed = False
        if "cache_validation" in result and not result["cache_validation"]:
            all_passed = False
        if "comparison" in result and not result["comparison"]:
            all_passed = False

    print(f"\nOverall: {'ALL PASSED' if all_passed else 'SOME FAILED'}")

    # Save results
    results_path = output_dir / "calibration_results.json"
    with open(results_path, "w") as f:
        json.dump(results, f, indent=2, default=str)
    print(f"Results saved to: {results_path}")

    sys.exit(0 if all_passed else 1)


if __name__ == "__main__":
    main()
