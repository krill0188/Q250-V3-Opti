#!/usr/bin/env python3
# =============================================================================
# Q250-V3-Opti: CI helper — DLA layer compatibility checker
# Checks which layers of a TensorRT engine can run on DLA (Deep Learning Accelerator).
# Track B Gate B1: DLA Execution + Fallback Verification
# =============================================================================
import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))


def check_dla_layer_support(engine_path: str, dla_core: int = 0) -> dict:
    """
    Check which layers in a TensorRT engine support DLA execution.
    
    Returns a dict with layer compatibility information.
    """
    try:
        import tensorrt as trt
    except ImportError as e:
        raise RuntimeError(f"TensorRT not available: {e}")

    TRT_LOGGER = trt.Logger(trt.Logger.WARNING)
    runtime = trt.Runtime(TRT_LOGGER)

    with open(engine_path, "rb") as f:
        engine = runtime.deserialize_cuda_engine(f.read())

    builder = trt.Builder(TRT_LOGGER)
    num_dla_cores = builder.num_DLA_cores

    results = {
        "engine_path": engine_path,
        "num_layers": engine.num_layers,
        "num_dla_cores": num_dla_cores,
        "layers": [],
        "dla_compatible_count": 0,
        "gpu_only_count": 0,
        "unknown_count": 0,
    }

    if num_dla_cores == 0:
        print("[WARN] No DLA cores available on this device")
        return results

    for i in range(engine.num_layers):
        layer = engine.get_layer(i)
        layer_info = {
            "index": i,
            "name": layer.name,
            "type": str(layer.type),
            "precision": str(layer.precision) if hasattr(layer, 'precision') else "unknown",
            "dla_supported": False,
        }

        # Check DLA support using builder.get_DLA_core()
        # In TensorRT, we can check if a layer can run on DLA
        try:
            # Try to set DLA core for this layer
            # Note: This is a simplified check - actual DLA assignment happens at build time
            # For runtime check, we check layer type compatibility
            
            # DLA-supported layer types (common ones):
            # Convolution, Pooling, Activation, ElementWise, etc.
            dla_supported_types = {
                trt.LayerType.CONVOLUTION,
                trt.LayerType.POOLING,
                trt.LayerType.ACTIVATION,
                trt.LayerType.ELEMENTWISE,
                trt.LayerType.FULLY_CONNECTED,
                trt.LayerType.SOFTMAX,
                trt.LayerType.CONCAT,
                trt.LayerType.SLICE,
                trt.LayerType.SHUFFLE,
                trt.LayerType.REDUCE,
                trt.LayerType.SCALE,
            }
            
            if layer.type in dla_supported_types:
                # Additional check: precision must be INT8 or FP16 for DLA
                if layer.precision in (trt.DataType.INT8, trt.DataType.HALF):
                    layer_info["dla_supported"] = True
                    results["dla_compatible_count"] += 1
                else:
                    layer_info["dla_supported"] = False
                    layer_info["reason"] = f"Precision {layer.precision} not supported on DLA"
                    results["gpu_only_count"] += 1
            else:
                layer_info["dla_supported"] = False
                layer_info["reason"] = f"Layer type {layer.type} not supported on DLA"
                results["gpu_only_count"] += 1
                
        except Exception as e:
            layer_info["dla_supported"] = False
            layer_info["reason"] = f"Check failed: {e}"
            results["unknown_count"] += 1

        results["layers"].append(layer_info)

    return results


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check DLA layer compatibility for TensorRT engine"
    )
    parser.add_argument("--engine", required=True, help="Path to TensorRT engine file")
    parser.add_argument("--output", help="Output JSON file (default: profiling/gate_b1_layer_compat.json)")
    parser.add_argument("--dla-core", type=int, default=0, help="DLA core index to check (default: 0)")
    args = parser.parse_args()

    engine_path = Path(args.engine)
    if not engine_path.exists():
        print(f"[FAIL] Engine not found: {engine_path}")
        return 1

    output_path = Path(args.output) if args.output else Path("profiling/gate_b1_layer_compat.json")

    print(f"[INFO] Checking DLA layer support for: {engine_path}")
    print(f"[INFO] DLA core: {args.dla_core}")

    try:
        results = check_dla_layer_support(str(engine_path), args.dla_core)
    except Exception as e:
        print(f"[FAIL] {e}")
        return 1

    # Print summary
    print(f"\n[INFO] DLA Layer Compatibility Summary:")
    print(f"  Total layers: {results['num_layers']}")
    print(f"  DLA compatible: {results['dla_compatible_count']}")
    print(f"  GPU only: {results['gpu_only_count']}")
    print(f"  Unknown: {results['unknown_count']}")
    print(f"  DLA cores available: {results['num_dla_cores']}")

    # Print incompatible layers
    incompatible = [l for l in results['layers'] if not l['dla_supported']]
    if incompatible:
        print(f"\n[INFO] Layers NOT compatible with DLA:")
        for layer in incompatible[:10]:  # Show first 10
            reason = layer.get('reason', 'unknown')
            print(f"  Layer {layer['index']} ({layer['name']}): {layer['type']} - {reason}")
        if len(incompatible) > 10:
            print(f"  ... and {len(incompatible) - 10} more")

    # Save JSON
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, 'w') as f:
        json.dump(results, f, indent=2)
    print(f"\n[OK] Results saved to: {output_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())

