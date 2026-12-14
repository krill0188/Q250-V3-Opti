"""Simulation Data Collection Pipeline for Non-GPS Training

Automates data collection from Gazebo + PX4 SITL for VIO/Optical Flow/EKF2 training.
Generates synchronized image sequences, IMU, ground truth poses, and optical flow labels.
"""

import asyncio
import os
import json
import time
from dataclasses import dataclass, field
from typing import List, Tuple, Optional, Dict, Any
from pathlib import Path
import numpy as np

# Conditional OpenCV import
try:
    import cv2
    CV2_AVAILABLE = True
except ImportError:
    cv2 = None
    CV2_AVAILABLE = False


@dataclass
class DataCollectorConfig:
    """Configuration for simulation data collection."""
    # Output
    output_dir: str = "~/datasets/q250_vio"
    sequence_length: int = 10
    max_sequences: int = 1000

    # Camera
    image_width: int = 512
    image_height: int = 256
    camera_fps: float = 30.0
    stereo_baseline: float = 0.12  # meters
    camera_model: str = "pinhole"  # "pinhole", "fisheye"

    # IMU
    imu_rate: float = 200.0
    accel_noise_std: float = 0.01
    gyro_noise_std: float = 0.001

    # Flight patterns
    pattern_types: List[str] = field(default_factory=lambda: [
        "hover", "circle", "figure8", "random_walk", "aggressive"
    ])
    pattern_duration: float = 30.0  # seconds per pattern

    # Environment
    lighting_conditions: List[str] = field(default_factory=lambda: [
        "bright", "dim", "shadows", "variable"
    ])
    texture_types: List[str] = field(default_factory=lambda: [
        "high", "medium", "low", "repetitive"
    ])

    # Ground truth
    save_ground_truth: bool = True
    save_optical_flow_gt: bool = True
    save_depth_gt: bool = True

    def __post_init__(self):
        self.output_dir = os.path.expanduser(self.output_dir)


@dataclass
class SequenceData:
    """Single collected sequence."""
    sequence_id: str
    timestamp: float
    pattern: str
    lighting: str
    texture: str

    # File paths (relative to output_dir)
    image_files: List[str] = field(default_factory=list)  # Left camera
    image_right_files: List[str] = field(default_factory=list)  # Right camera
    imu_file: str = ""
    gt_poses_file: str = ""
    gt_velocities_file: str = ""
    optical_flow_gt_file: str = ""
    depth_gt_files: List[str] = field(default_factory=list)

    # Metadata
    camera_matrix: np.ndarray = field(default_factory=lambda: np.eye(3))
    camera_matrix_right: np.ndarray = field(default_factory=lambda: np.eye(3))
    baseline: float = 0.12
    duration: float = 0.0


class SimulationDataCollector:
    """
    Collects synchronized sensor data from Gazebo SITL for VIO training.

    Requires:
    - PX4 SITL with Gazebo running
    - MAVROS or MAVSDK connection
    - ROS2 topics for camera, IMU, ground truth
    """

    def __init__(self, config: DataCollectorConfig = None):
        if not self._check_cv2():
            raise ImportError("SimulationDataCollector requires opencv-python. Install with: pip install opencv-python-headless")

        self.config = config or DataCollectorConfig()
        self.output_path = Path(self.config.output_dir)
        self.output_path.mkdir(parents=True, exist_ok=True)

        # Create subdirectories
        (self.output_path / "images_left").mkdir(exist_ok=True)
        (self.output_path / "images_right").mkdir(exist_ok=True)
        (self.output_path / "depth").mkdir(exist_ok=True)
        (self.output_path / "imu").mkdir(exist_ok=True)
        (self.output_path / "poses").mkdir(exist_ok=True)
        (self.output_path / "optical_flow").mkdir(exist_ok=True)
        (self.output_path / "metadata").mkdir(exist_ok=True)

        self.current_sequence: Optional[SequenceData] = None
        self.frame_count = 0
        self.sequence_count = 0

        # Camera intrinsics (typical for 512x256)
        self.camera_matrix = np.array([
            [320.0, 0, 256.0],
            [0, 320.0, 128.0],
            [0, 0, 1.0]
        ], dtype=np.float32)

    @staticmethod
    def _check_cv2() -> bool:
        """Check OpenCV availability at runtime."""
        try:
            import cv2
            return True
        except ImportError:
            return False

    async def collect_dataset(self, num_sequences: int = None) -> List[SequenceData]:
        """
        Main collection loop.

        Args:
            num_sequences: Number of sequences to collect (default from config)

        Returns:
            List of collected SequenceData
        """
        num_sequences = num_sequences or self.config.max_sequences
        sequences = []

        for pattern in self.config.pattern_types:
            for lighting in self.config.lighting_conditions:
                for texture in self.config.texture_types:
                    if self.sequence_count >= num_sequences:
                        break

                    print(f"\nCollecting sequence {self.sequence_count + 1}/{num_sequences}")
                    print(f"  Pattern: {pattern}, Lighting: {lighting}, Texture: {texture}")

                    seq = await self._collect_sequence(pattern, lighting, texture)
                    if seq:
                        sequences.append(seq)
                        self._save_sequence_metadata(seq)
                        self.sequence_count += 1

        # Save dataset index
        self._save_dataset_index(sequences)
        return sequences

    async def _collect_sequence(
        self,
        pattern: str,
        lighting: str,
        texture: str,
    ) -> Optional[SequenceData]:
        """Collect a single flight sequence."""
        seq_id = f"seq_{self.sequence_count:05d}_{pattern}_{lighting}_{texture}"
        timestamp = time.time()

        seq = SequenceData(
            sequence_id=seq_id,
            timestamp=timestamp,
            pattern=pattern,
            lighting=lighting,
            texture=texture,
            camera_matrix=self.camera_matrix,
            baseline=self.config.stereo_baseline,
        )

        self.current_sequence = seq
        self.frame_count = 0

        # Setup environment (lighting, texture)
        await self._setup_environment(lighting, texture)

        # Execute flight pattern
        try:
            await self._execute_pattern(pattern, seq)
        except Exception as e:
            print(f"  Error during collection: {e}")
            return None

        seq.duration = time.time() - timestamp
        return seq

    async def _setup_environment(self, lighting: str, texture: str):
        """Configure Gazebo environment lighting and textures."""
        # This would use Gazebo services to modify environment
        # For now, placeholder
        print(f"  Setting up environment: {lighting} lighting, {texture} texture")
        await asyncio.sleep(0.5)

    async def _execute_pattern(self, pattern: str, seq: SequenceData):
        """Execute flight pattern and collect data."""
        duration = self.config.pattern_duration
        dt = 1.0 / self.config.camera_fps
        num_frames = int(duration * self.config.camera_fps)

        print(f"  Collecting {num_frames} frames over {duration}s")

        # Start data recording
        imu_buffer = []
        pose_buffer = []
        vel_buffer = []

        for i in range(num_frames):
            frame_start = time.time()

            # Get sensor data (would come from MAVROS/ROS2 topics)
            img_left, img_right = await self._get_stereo_images()
            imu_data = await self._get_imu()
            gt_pose = await self._get_ground_truth_pose()
            gt_vel = await self._get_ground_truth_velocity()
            depth = await self._get_depth()

            # Save images
            left_path = f"images_left/{seq.sequence_id}_{i:05d}.png"
            right_path = f"images_right/{seq.sequence_id}_{i:05d}.png"
            cv2.imwrite(str(self.output_path / left_path), img_left)
            cv2.imwrite(str(self.output_path / right_path), img_right)

            if self.config.save_depth_gt and depth is not None:
                depth_path = f"depth/{seq.sequence_id}_{i:05d}.npy"
                np.save(self.output_path / depth_path, depth)
                seq.depth_gt_files.append(depth_path)

            # Buffer IMU and poses
            imu_buffer.append(imu_data)
            pose_buffer.append(gt_pose)
            vel_buffer.append(gt_vel)

            seq.image_files.append(left_path)
            seq.image_right_files.append(right_path)
            self.frame_count += 1

            # Compute optical flow ground truth
            if self.config.save_optical_flow_gt and i > 0:
                flow_gt = self._compute_gt_optical_flow(
                    seq.image_files[-2], seq.image_files[-1],
                    pose_buffer[-2], pose_buffer[-1],
                    self.camera_matrix
                )
                flow_path = f"optical_flow/{seq.sequence_id}_{i:05d}.npz"
                np.savez(
                    self.output_path / flow_path,
                    flow=flow_gt['flow'],
                    mask=flow_gt['mask'],
                    camera_matrix=self.camera_matrix,
                )
                seq.optical_flow_gt_file = flow_path

            # Maintain frame rate
            elapsed = time.time() - frame_start
            sleep_time = max(0, dt - elapsed)
            await asyncio.sleep(sleep_time)

        # Save IMU data
        imu_path = f"imu/{seq.sequence_id}.npz"
        np.savez(
            self.output_path / imu_path,
            timestamps=np.array([d['timestamp'] for d in imu_buffer]),
            accel=np.array([d['accel'] for d in imu_buffer]),
            gyro=np.array([d['gyro'] for d in imu_buffer]),
        )
        seq.imu_file = imu_path

        # Save ground truth poses
        poses_path = f"poses/{seq.sequence_id}.npz"
        np.savez(
            self.output_path / poses_path,
            timestamps=np.array([p['timestamp'] for p in pose_buffer]),
            positions=np.array([p['position'] for p in pose_buffer]),
            quaternions=np.array([p['quaternion'] for p in pose_buffer]),
            velocities=np.array([v['velocity'] for v in vel_buffer]),
        )
        seq.gt_poses_file = poses_path
        seq.gt_velocities_file = poses_path

    async def _get_stereo_images(self) -> Tuple[np.ndarray, np.ndarray]:
        """Get stereo image pair from camera (placeholder)."""
        # In real implementation, subscribe to ROS2 camera topics
        # Return synthetic images for now
        h, w = self.config.image_height, self.config.image_width
        left = np.random.randint(0, 255, (h, w, 3), dtype=np.uint8)
        right = np.random.randint(0, 255, (h, w, 3), dtype=np.uint8)
        return left, right

    async def _get_imu(self) -> Dict[str, Any]:
        """Get IMU measurement (placeholder)."""
        return {
            'timestamp': time.time(),
            'accel': np.random.randn(3) * 0.1 + [0, 0, -9.81],
            'gyro': np.random.randn(3) * 0.01,
        }

    async def _get_ground_truth_pose(self) -> Dict[str, Any]:
        """Get ground truth pose from Gazebo (placeholder)."""
        return {
            'timestamp': time.time(),
            'position': np.random.randn(3),
            'quaternion': np.array([1.0, 0.0, 0.0, 0.0]),
        }

    async def _get_ground_truth_velocity(self) -> Dict[str, Any]:
        """Get ground truth velocity (placeholder)."""
        return {
            'timestamp': time.time(),
            'velocity': np.random.randn(3) * 0.5,
        }

    async def _get_depth(self) -> Optional[np.ndarray]:
        """Get ground truth depth map (placeholder)."""
        h, w = self.config.image_height, self.config.image_width
        return np.random.rand(h, w).astype(np.float32) * 10.0

    def _compute_gt_optical_flow(
        self,
        img1_path: str,
        img2_path: str,
        pose1: Dict,
        pose2: Dict,
        K: np.ndarray,
    ) -> Dict[str, np.ndarray]:
        """Compute ground truth optical flow from camera motion."""
        # This would use the known camera motion to compute exact flow
        # Placeholder: return random flow
        h, w = self.config.image_height, self.config.image_width
        flow = np.random.randn(h, w, 2).astype(np.float32) * 5.0
        mask = np.ones((h, w), dtype=np.uint8)
        return {'flow': flow, 'mask': mask}

    def _save_sequence_metadata(self, seq: SequenceData):
        """Save sequence metadata as JSON."""
        meta = {
            'sequence_id': seq.sequence_id,
            'timestamp': seq.timestamp,
            'pattern': seq.pattern,
            'lighting': seq.lighting,
            'texture': seq.texture,
            'duration': seq.duration,
            'num_frames': len(seq.image_files),
            'camera_matrix': seq.camera_matrix.tolist(),
            'camera_matrix_right': seq.camera_matrix_right.tolist(),
            'baseline': seq.baseline,
            'image_files': seq.image_files,
            'image_right_files': seq.image_right_files,
            'imu_file': seq.imu_file,
            'gt_poses_file': seq.gt_poses_file,
            'gt_velocities_file': seq.gt_velocities_file,
            'optical_flow_gt_file': seq.optical_flow_gt_file,
            'depth_gt_files': seq.depth_gt_files,
        }

        meta_path = self.output_path / "metadata" / f"{seq.sequence_id}.json"
        with open(meta_path, 'w') as f:
            json.dump(meta, f, indent=2)

    def _save_dataset_index(self, sequences: List[SequenceData]):
        """Save dataset index file."""
        index = {
            'dataset_name': 'q250_vio_sim',
            'created': time.time(),
            'config': {
                'image_width': self.config.image_width,
                'image_height': self.config.image_height,
                'camera_fps': self.config.camera_fps,
                'imu_rate': self.config.imu_rate,
                'stereo_baseline': self.config.stereo_baseline,
                'pattern_types': self.config.pattern_types,
                'lighting_conditions': self.config.lighting_conditions,
                'texture_types': self.config.texture_types,
            },
            'sequences': [
                {
                    'sequence_id': s.sequence_id,
                    'pattern': s.pattern,
                    'lighting': s.lighting,
                    'texture': s.texture,
                    'num_frames': len(s.image_files),
                    'duration': s.duration,
                }
                for s in sequences
            ],
            'total_sequences': len(sequences),
            'total_frames': sum(len(s.image_files) for s in sequences),
        }

        index_path = self.output_path / "dataset_index.json"
        with open(index_path, 'w') as f:
            json.dump(index, f, indent=2)

        print(f"\nDataset saved to {self.output_path}")
        print(f"  Total sequences: {len(sequences)}")
        print(f"  Total frames: {sum(len(s.image_files) for s in sequences)}")


def create_training_split(
    dataset_path: str,
    train_ratio: float = 0.7,
    val_ratio: float = 0.15,
    test_ratio: float = 0.15,
    seed: int = 42,
) -> Dict[str, List[str]]:
    """
    Create train/val/test split for dataset.

    Args:
        dataset_path: Path to dataset index.json
        train_ratio: Training set ratio
        val_ratio: Validation set ratio
        test_ratio: Test set ratio
        seed: Random seed

    Returns:
        Dict with 'train', 'val', 'test' sequence IDs
    """
    np.random.seed(seed)

    with open(Path(dataset_path) / "dataset_index.json", 'r') as f:
        index = json.load(f)

    sequence_ids = [s['sequence_id'] for s in index['sequences']]
    np.random.shuffle(sequence_ids)

    n = len(sequence_ids)
    n_train = int(n * train_ratio)
    n_val = int(n * val_ratio)

    return {
        'train': sequence_ids[:n_train],
        'val': sequence_ids[n_train:n_train + n_val],
        'test': sequence_ids[n_train + n_val:],
    }


def load_sequence(dataset_path: str, sequence_id: str) -> Dict[str, Any]:
    """Load a complete sequence with all sensor data."""
    seq_path = Path(dataset_path)

    # Load metadata
    with open(seq_path / "metadata" / f"{sequence_id}.json", 'r') as f:
        meta = json.load(f)

    # Load images
    images_left = []
    for img_file in meta['image_files']:
        img = cv2.imread(str(seq_path / img_file))
        images_left.append(img)

    images_right = []
    for img_file in meta['image_right_files']:
        img = cv2.imread(str(seq_path / img_file))
        images_right.append(img)

    # Load IMU
    imu_data = np.load(seq_path / meta['imu_file'])

    # Load poses
    pose_data = np.load(seq_path / meta['gt_poses_file'])

    # Load optical flow if available
    flow_data = None
    if meta['optical_flow_gt_file']:
        flow_data = np.load(seq_path / meta['optical_flow_gt_file'])

    return {
        'meta': meta,
        'images_left': images_left,
        'images_right': images_right,
        'imu': imu_data,
        'poses': pose_data,
        'optical_flow': flow_data,
    }