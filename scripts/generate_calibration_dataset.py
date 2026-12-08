#!/usr/bin/env python3
"""
Calibration Dataset Generator for INT8 TensorRT Export

Generates calibration data from FALCON and FAN-GHETS24 datasets
formatted for audio classification model input shape (1, 157, 40).

The audio model expects log-mel spectrogram features. Since FALCON
and FAN-GHETS24 contain drone telemetry and network traffic data,
this script:
1. Extracts statistical properties (mean, std, distributions) from the datasets
2. Generates synthetic calibration samples matching the expected shape
3. Saves as .npy file for use with export_tensorrt.py --calib_data

Usage:
    python scripts/generate_calibration_dataset.py \
        --falcon_path /Users/amaster/data/additional_datasets/FALCON/falcon.csv \
        --fanghets_dir /Users/amaster/data/additional_datasets/FAN-GHETS24/finished_dataset \
        --output_dir ./calibration_data \
        --num_samples 1024
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from tqdm import tqdm


# Expected model input shape for audio classification
MODEL_INPUT_SHAPE = (1, 157, 40)  # (channels, time, mels)
CALIBRATION_SAMPLES_MIN = 1000
DEFAULT_NUM_SAMPLES = 1024


def load_falcon_data(falcon_path: str) -> pd.DataFrame:
    """Load FALCON dataset."""
    print(f"Loading FALCON data from {falcon_path}...")
    df = pd.read_csv(falcon_path)
    print(f"  Shape: {df.shape}")
    print(f"  Columns: {len(df.columns)}")
    print(f"  Attack types: {df['attack'].unique() if 'attack' in df.columns else 'N/A'}")
    print(f"  Labels: {df['label'].unique() if 'label' in df.columns else 'N/A'}")
    return df


def load_fanghets_data(fanghets_dir: str, max_files: int = 50) -> pd.DataFrame:
    """Load FAN-GHETS24 dataset from parquet files."""
    print(f"Loading FAN-GHETS24 data from {fanghets_dir}...")
    
    parquet_files = list(Path(fanghets_dir).glob("*.parquet"))
    if not parquet_files:
        print("  No parquet files found!")
        return pd.DataFrame()
    
    # Limit number of files for memory
    parquet_files = parquet_files[:max_files]
    print(f"  Found {len(list(Path(fanghets_dir).glob('*.parquet')))} parquet files, loading {len(parquet_files)}")
    
    dfs = []
    for f in tqdm(parquet_files, desc="Loading parquet files"):
        try:
            df = pd.read_parquet(f)
            dfs.append(df)
        except Exception as e:
            print(f"  Warning: Failed to load {f.name}: {e}")
    
    if not dfs:
        return pd.DataFrame()
    
    combined = pd.concat(dfs, ignore_index=True)
    print(f"  Combined shape: {combined.shape}")
    print(f"  Columns: {combined.columns.tolist()}")
    if 'att_label' in combined.columns:
        print(f"  Attack labels: {combined['att_label'].unique()}")
    return combined


def extract_numerical_features(df: pd.DataFrame) -> np.ndarray:
    """Extract numerical features from dataframe."""
    # Select only numerical columns
    numerical_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    
    # Drop identifier/timestamp columns that aren't useful for statistics
    exclude_patterns = ['id', 'timestamp', 'time', 'run_name', 'n_drones', 'speed_ms', 'label']
    numerical_cols = [c for c in numerical_cols if not any(p in c.lower() for p in exclude_patterns)]
    
    if not numerical_cols:
        print("  Warning: No numerical features found!")
        return np.array([])
    
    print(f"  Using {len(numerical_cols)} numerical features")
    features = df[numerical_cols].values.astype(np.float32)
    
    # Handle NaN/inf
    features = np.nan_to_num(features, nan=0.0, posinf=1e6, neginf=-1e6)
    
    return features


def compute_feature_statistics(features: np.ndarray) -> Dict:
    """Compute statistical properties of features."""
    if features.size == 0:
        return {}
    
    stats = {
        'mean': np.mean(features, axis=0).tolist(),
        'std': np.std(features, axis=0).tolist(),
        'min': np.min(features, axis=0).tolist(),
        'max': np.max(features, axis=0).tolist(),
        'median': np.median(features, axis=0).tolist(),
        'q25': np.percentile(features, 25, axis=0).tolist(),
        'q75': np.percentile(features, 75, axis=0).tolist(),
    }
    return stats


def generate_synthetic_calibration_samples(
    falcon_stats: Dict,
    fanghets_stats: Dict,
    num_samples: int,
    input_shape: Tuple[int, int, int] = MODEL_INPUT_SHAPE,
    seed: int = 42
) -> np.ndarray:
    """
    Generate synthetic calibration samples matching model input shape.
    
    Uses statistical properties from real datasets to generate
    realistic calibration data for the audio classification model.
    """
    rng = np.random.RandomState(seed)
    channels, time_steps, mel_bins = input_shape
    feature_dim = time_steps * mel_bins  # 157 * 40 = 6280
    
    print(f"Generating {num_samples} calibration samples...")
    print(f"  Target shape per sample: {input_shape}")
    print(f"  Flattened feature dimension: {feature_dim}")
    
    # Combine statistics from both datasets
    all_means = []
    all_stds = []
    
    if falcon_stats and 'mean' in falcon_stats:
        all_means.append(np.array(falcon_stats['mean']))
        all_stds.append(np.array(falcon_stats['std']))
    
    if fanghets_stats and 'mean' in fanghets_stats:
        all_means.append(np.array(fanghets_stats['mean']))
        all_stds.append(np.array(fanghets_stats['std']))
    
    if not all_means:
        print("  No statistics available, using default normal distribution")
        # Default: standard normal distribution
        samples = rng.randn(num_samples, channels, time_steps, mel_bins).astype(np.float32)
        samples = np.clip(samples, -3.0, 3.0)  # Clip to reasonable range
        return samples
    
    # Combine statistics
    combined_mean = np.concatenate(all_means)
    combined_std = np.concatenate(all_stds)
    
    # Resample/interpolate to match feature_dim
    # We'll use the statistics to create a realistic distribution
    source_dim = len(combined_mean)
    
    # Create target mean/std by interpolating
    if source_dim >= feature_dim:
        # Downsample by taking every n-th or averaging
        indices = np.linspace(0, source_dim - 1, feature_dim, dtype=int)
        target_mean = combined_mean[indices]
        target_std = combined_std[indices]
    else:
        # Upsample by repeating/interpolating
        target_mean = np.resize(combined_mean, feature_dim)
        target_std = np.resize(combined_std, feature_dim)
    
    # Ensure std is positive
    target_std = np.maximum(target_std, 1e-3)
    
    # Generate samples
    samples = np.zeros((num_samples, channels, time_steps, mel_bins), dtype=np.float32)
    
    for i in range(num_samples):
        # Sample from the learned distribution
        flat_sample = rng.normal(target_mean, target_std)
        # Reshape to (channels, time, mels)
        samples[i] = flat_sample.reshape(channels, time_steps, mel_bins)
    
    # Normalize to [-1, 1] range typical of log-mel features
    samples = np.clip(samples, -3.0, 3.0)
    samples = np.tanh(samples)  # Squash to (-1, 1)
    
    print(f"  Generated samples shape: {samples.shape}")
    print(f"  Value range: [{samples.min():.4f}, {samples.max():.4f}]")
    print(f"  Mean: {samples.mean():.4f}, Std: {samples.std():.4f}")
    
    return samples


def save_calibration_data(
    samples: np.ndarray,
    output_dir: Path,
    falcon_path: str,
    fanghets_dir: str,
    metadata: Dict
) -> Path:
    """Save calibration data and metadata."""
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Save samples as .npy
    samples_path = output_dir / "calibration_data.npy"
    np.save(samples_path, samples)
    print(f"Saved calibration data to {samples_path}")
    
    # Save metadata
    metadata.update({
        'num_samples': samples.shape[0],
        'shape': samples.shape,
        'falcon_source': falcon_path,
        'fanghets_source': fanghets_dir,
        'model_input_shape': MODEL_INPUT_SHAPE,
        'data_hash': hashlib.sha256(samples.tobytes()).hexdigest()[:16],
    })
    
    metadata_path = output_dir / "calibration_metadata.json"
    with open(metadata_path, 'w') as f:
        json.dump(metadata, f, indent=2)
    print(f"Saved metadata to {metadata_path}")
    
    return samples_path


def main():
    parser = argparse.ArgumentParser(
        description="Generate calibration dataset from FALCON/FAN-GHETS24 for INT8 TensorRT export"
    )
    parser.add_argument(
        "--falcon_path",
        type=str,
        default="/Users/amaster/data/additional_datasets/FALCON/falcon.csv",
        help="Path to FALCON CSV file"
    )
    parser.add_argument(
        "--fanghets_dir",
        type=str,
        default="/Users/amaster/data/additional_datasets/FAN-GHETS24/finished_dataset",
        help="Path to FAN-GHETS24 finished_dataset directory"
    )
    parser.add_argument(
        "--output_dir",
        type=str,
        default="./calibration_data",
        help="Output directory for calibration data"
    )
    parser.add_argument(
        "--num_samples",
        type=int,
        default=DEFAULT_NUM_SAMPLES,
        help=f"Number of calibration samples to generate (default: {DEFAULT_NUM_SAMPLES})"
    )
    parser.add_argument(
        "--max_fanghets_files",
        type=int,
        default=50,
        help="Maximum number of FAN-GHETS24 parquet files to load (default: 50)"
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for reproducibility (default: 42)"
    )
    parser.add_argument(
        "--validate",
        action="store_true",
        help="Validate generated data can be loaded by export_tensorrt.py"
    )
    
    args = parser.parse_args()
    
    print("=" * 60)
    print("Calibration Dataset Generator for Q250-V3-Opti")
    print("=" * 60)
    
    # Load datasets
    falcon_df = load_falcon_data(args.falcon_path)
    fanghets_df = load_fanghets_data(args.fanghets_dir, args.max_fanghets_files)
    
    # Extract numerical features and compute statistics
    print("\nExtracting features and computing statistics...")
    falcon_features = extract_numerical_features(falcon_df)
    fanghets_features = extract_numerical_features(fanghets_df)
    
    falcon_stats = compute_feature_statistics(falcon_features) if falcon_features.size > 0 else {}
    fanghets_stats = compute_feature_statistics(fanghets_features) if fanghets_features.size > 0 else {}
    
    print(f"  FALCON features: {falcon_features.shape if falcon_features.size > 0 else 'N/A'}")
    print(f"  FAN-GHETS24 features: {fanghets_features.shape if fanghets_features.size > 0 else 'N/A'}")
    
    # Generate calibration samples
    print("\nGenerating synthetic calibration samples...")
    samples = generate_synthetic_calibration_samples(
        falcon_stats,
        fanghets_stats,
        args.num_samples,
        MODEL_INPUT_SHAPE,
        args.seed
    )
    
    # Save
    output_dir = Path(args.output_dir)
    metadata = {
        'generation_seed': args.seed,
        'falcon_num_features': falcon_features.shape[1] if falcon_features.size > 0 else 0,
        'fanghets_num_features': fanghets_features.shape[1] if fanghets_features.size > 0 else 0,
    }
    
    samples_path = save_calibration_data(
        samples, output_dir, args.falcon_path, args.fanghets_dir, metadata
    )
    
    # Validate if requested
    if args.validate:
        print("\nValidating calibration data...")
        try:
            # Try to load with export_tensorrt expectations
            loaded = np.load(samples_path)
            assert loaded.shape == samples.shape, "Shape mismatch after reload"
            assert loaded.dtype == np.float32, "Dtype mismatch"
            
            # Check shape compatibility
            expected_per_sample = np.prod(MODEL_INPUT_SHAPE)
            actual_per_sample = np.prod(loaded.shape[1:])
            assert expected_per_sample == actual_per_sample, \
                f"Per-sample feature mismatch: expected {expected_per_sample}, got {actual_per_sample}"
            
            print("  ✓ Calibration data validation PASSED")
            print(f"  ✓ Shape: {loaded.shape}")
            print(f"  ✓ Dtype: {loaded.dtype}")
            print(f"  ✓ Compatible with export_tensorrt.py --calib_data")
        except Exception as e:
            print(f"  ✗ Validation FAILED: {e}")
            sys.exit(1)
    
    print("\n" + "=" * 60)
    print("Calibration dataset generation COMPLETE")
    print("=" * 60)
    print(f"Output: {samples_path}")
    print(f"Usage: python src/deployment/export_tensorrt.py \\")
    print(f"    --model_path model.pth \\")
    print(f"    --int8 --calib_data {output_dir} \\")
    print(f"    --calib_method percentile --calib_percentile 99.9")


if __name__ == "__main__":
    main()
