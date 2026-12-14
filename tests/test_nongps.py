"""Tests for Non-GPS Module (VIO, Optical Flow, EKF2 Fusion)"""

import numpy as np
import pytest
import math
import json
import time

# Conditional imports
try:
    import torch
    TORCH_AVAILABLE = True
except ImportError:
    TORCH_AVAILABLE = False

try:
    import cv2
    CV2_AVAILABLE = True
except ImportError:
    CV2_AVAILABLE = False

from nongps.vio_network import VIONetwork, VIOConfig, vio_loss
from nongps.optical_flow import (
    OpticalFlowFusion,
    OpticalFlowConfig,
    FlowResult,
    create_camera_matrix,
    flow_to_velocity,
)
from nongps.ekf2_fusion import (
    EKF2Fusion,
    EKF2Config,
    FusionState,
    create_ekf2_from_px4_params,
)
from nongps.data_collector import (
    DataCollectorConfig,
    SequenceData,
    SimulationDataCollector,
    create_training_split,
)


class TestVIONetwork:
    """Test VIO Network."""

    @pytest.fixture
    def config(self):
        return VIOConfig(
            image_height=128,
            image_width=256,
            sequence_length=5,
            cnn_channels=[16, 32, 64],
            cnn_kernel_sizes=[3, 3, 3],
            cnn_strides=[2, 2, 2],
            lstm_hidden_size=256,
            lstm_num_layers=1,
        )

    @pytest.fixture
    def model(self, config):
        return VIONetwork(config)

    @pytest.mark.skipif(not TORCH_AVAILABLE, reason="torch not installed")
    def test_model_initialization(self, model):
        """Test model initializes correctly."""
        assert model is not None
        assert hasattr(model, 'cnn')
        assert hasattr(model, 'lstm')
        assert hasattr(model, 'pose_regressor')

    @pytest.mark.skipif(not TORCH_AVAILABLE, reason="torch not installed")
    def test_forward_pass(self, model):
        """Test forward pass with mono images."""
        batch_size = 2
        seq_len = 5
        C, H, W = 3, 128, 256

        images = torch.randn(batch_size, seq_len, C, H, W)
        imu = torch.randn(batch_size, seq_len, 6)

        poses = model(images, imu)

        assert poses.shape == (batch_size, seq_len - 1, 6)

    @pytest.mark.skipif(not TORCH_AVAILABLE, reason="torch not installed")
    def test_forward_pass_stereo(self, model):
        """Test forward pass with stereo images."""
        batch_size = 1
        seq_len = 4
        C, H, W = 3, 128, 256

        # Stereo: (B, seq_len, 2, C, H, W)
        images = torch.randn(batch_size, seq_len, 2, C, H, W)
        imu = torch.randn(batch_size, seq_len, 6)

        poses = model(images, imu)

        assert poses.shape == (batch_size, seq_len - 1, 6)

    @pytest.mark.skipif(not TORCH_AVAILABLE, reason="torch not installed")
    def test_predict_single(self, model):
        """Test single frame prediction."""
        C, H, W = 3, 128, 256

        img_prev = torch.randn(1, C, H, W)
        img_curr = torch.randn(1, C, H, W)
        imu_prev = torch.randn(1, 6)

        pose = model.predict_single(img_prev, img_curr, imu_prev)

        assert pose.shape == (1, 6)

    @pytest.mark.skipif(not TORCH_AVAILABLE, reason="torch not installed")
    def test_vio_loss(self):
        """Test VIO loss computation."""
        pred = torch.randn(2, 4, 6)
        gt = torch.randn(2, 4, 6)

        loss, loss_dict = vio_loss(pred, gt, beta=0.1)

        assert 'total' in loss_dict
        assert 'translation' in loss_dict
        assert 'rotation' in loss_dict
        assert loss.item() > 0

    @pytest.mark.skipif(not TORCH_AVAILABLE, reason="torch not installed")
    def test_save_load_model(self, model, tmp_path):
        """Test model checkpoint save/load."""
        import torch.optim as optim

        optimizer = optim.Adam(model.parameters(), lr=1e-4)
        checkpoint_path = tmp_path / "vio_model.pth"

        from nongps.vio_network import save_vio_model, load_vio_model

        save_vio_model(model, optimizer, epoch=5, loss=0.123, checkpoint_path=str(checkpoint_path))
        loaded_model = load_vio_model(str(checkpoint_path))

        # Check parameters match
        for p1, p2 in zip(model.parameters(), loaded_model.parameters()):
            assert torch.allclose(p1, p2)


class TestOpticalFlowFusion:
    """Test Optical Flow Fusion."""

    @pytest.fixture
    def config(self):
        return OpticalFlowConfig(
            flow_method="lucas_kanade",
            max_features=100,
            window_size=15,
        )

    @pytest.fixture
    def fusion(self, config):
        return OpticalFlowFusion(config)

    @pytest.mark.skipif(not CV2_AVAILABLE, reason="opencv not installed")
    def test_sparse_flow_computation(self, fusion):
        """Test Lucas-Kanade sparse flow."""
        # Create two frames with known translation
        h, w = 256, 512
        prev = np.zeros((h, w), dtype=np.uint8)
        curr = np.zeros((h, w), dtype=np.uint8)

        # Add trackable features
        for i in range(10):
            x, y = 50 + i * 40, 100
            cv2.circle(prev, (x, y), 5, 255, -1)
            cv2.circle(curr, (x + 5, y + 2), 5, 255, -1)  # Translated

        result = fusion.compute_flow(prev, curr)

        assert isinstance(result, FlowResult)
        assert result.method == "lucas_kanade"
        assert len(result.flow_vectors) > 0
        assert len(result.keypoints_prev) == len(result.flow_vectors)

    @pytest.mark.skipif(not CV2_AVAILABLE, reason="opencv not installed")
    def test_dense_flow_computation(self, fusion):
        """Test Farneback dense flow."""
        fusion.config.flow_method = "farneback"

        h, w = 128, 256
        prev = np.random.randint(0, 255, (h, w), dtype=np.uint8)
        curr = np.roll(prev, shift=3, axis=1)  # Horizontal translation

        result = fusion.compute_flow(prev, curr)

        assert isinstance(result, FlowResult)
        assert result.method == "farneback"
        assert result.flow_vectors.shape[1] == 2

    def test_velocity_estimation(self, fusion):
        """Test velocity estimation from flow."""
        # Create synthetic flow result
        h, w = 128, 256
        keypoints = np.array([[100, 100], [200, 100], [150, 150]], dtype=np.float32)
        flow_vecs = np.array([[5.0, 2.0], [4.8, 2.1], [5.1, 1.9]], dtype=np.float32)

        result = FlowResult(
            flow_vectors=flow_vecs,
            confidence=np.array([0.9, 0.85, 0.95]),
            keypoints_prev=keypoints,
            keypoints_curr=keypoints + flow_vecs,
            status=np.ones(3, dtype=np.uint8),
            error=np.zeros(3),
            method="test",
            timestamp=0.0,
        )

        K = create_camera_matrix(320, 320, 128, 64)
        velocity, confidence = fusion.estimate_velocity_from_flow(
            result, K, dt=1/30, altitude=10.0
        )

        assert velocity.shape == (3,)
        assert 0 <= confidence <= 1
        # Should estimate backward motion (negative vx for forward flow)
        assert velocity[0] < 0  # Forward motion creates backward flow

    def test_fusion_with_vio(self, fusion):
        """Test VIO + Optical Flow fusion."""
        vio_vel = np.array([1.0, 0.5, -0.1])
        vio_cov = np.eye(3) * 0.05**2
        flow_vel = np.array([1.1, 0.4, 0.0])
        flow_conf = 0.8

        fused_vel, fused_cov = fusion.fuse_with_vio(
            vio_vel, vio_cov, flow_vel, flow_conf
        )

        assert fused_vel.shape == (3,)
        assert fused_cov.shape == (3, 3)
        # Fused should be between the two
        assert np.allclose(fused_vel, vio_vel, atol=0.2)

    def test_flow_to_velocity_standalone(self):
        """Test standalone flow_to_velocity function."""
        flow = np.array([[5.0, 0.0], [4.0, 1.0], [6.0, -1.0]], dtype=np.float32)
        keypoints = np.array([[100, 100], [200, 100], [150, 150]], dtype=np.float32)
        K = create_camera_matrix(320, 320, 128, 64)

        vel = flow_to_velocity(flow, keypoints, K, dt=1/30, altitude=10.0)

        assert vel.shape == (3,)
        assert vel[2] == 0.0  # No vertical from horizontal camera


class TestEKF2Fusion:
    """Test EKF2 Fusion."""

    @pytest.fixture
    def config(self):
        return EKF2Config(
            accel_noise=0.1,
            gyro_noise=0.01,
            imu_rate=100.0,
        )

    @pytest.fixture
    def ekf(self, config):
        return EKF2Fusion(config)

    def test_initialization(self, ekf):
        """Test filter initialization."""
        ekf.initialize(
            pos=np.array([0, 0, -10]),
            vel=np.array([0, 0, 0]),
            quat=np.array([1, 0, 0, 0]),
            timestamp=0.0,
        )

        assert ekf.state is not None
        assert ekf.state.initialized
        assert np.allclose(ekf.state.pos, [0, 0, -10])
        assert np.allclose(ekf.state.quat, [1, 0, 0, 0])

    def test_predict_step(self, ekf):
        """Test IMU prediction step."""
        ekf.initialize(timestamp=0.0)

        imu_meas = {
            'accel': np.array([0.0, 0.0, -9.81]),
            'gyro': np.array([0.0, 0.0, 0.0]),
        }

        ekf.predict(imu_meas, dt=0.01)

        # Position should not change (no velocity, no accel after gravity comp)
        assert ekf.state.initialized
        assert ekf.state.timestamp == 0.01

    def test_predict_with_velocity(self, ekf):
        """Test prediction with initial velocity."""
        ekf.initialize(
            pos=np.array([0, 0, -10]),
            vel=np.array([2.0, 0.0, 0.0]),
            timestamp=0.0,
        )

        imu_meas = {
            'accel': np.array([0.0, 0.0, -9.81]),
            'gyro': np.array([0.0, 0.0, 0.0]),
        }

        ekf.predict(imu_meas, dt=1.0)

        # Position should update with velocity
        state = ekf.get_state()
        assert state['pos'][0] > 0  # Moved forward

    def test_update_vio(self, ekf):
        """Test VIO measurement update."""
        ekf.initialize(pos=np.array([0, 0, -10]), timestamp=0.0)

        # Simulate VIO measurement - small velocity innovation to avoid Mahalanobis rejection
        ekf.update_vio(
            pos=np.array([1.0, 0.5, -10.1]),
            vel=np.array([0.1, 0.05, 0.0]),  # Small velocity to stay within threshold
            quat=np.array([1, 0, 0, 0]),
            timestamp=1.0,
        )

        state = ekf.get_state()
        # Position should be corrected toward measurement
        assert abs(state['pos'][0] - 1.0) < 0.5

    def test_update_optical_flow(self, ekf):
        """Test optical flow velocity update."""
        ekf.initialize(
            pos=np.array([0, 0, -10]),
            vel=np.array([1.0, 0.0, 0.0]),
            timestamp=0.0,
        )

        ekf.update_optical_flow(
            velocity=np.array([1.1, 0.05, 0.0]),
            timestamp=0.1,
        )

        state = ekf.get_state()
        # Velocity should be corrected
        assert abs(state['vel'][0] - 1.1) < 0.2

    def test_get_state(self, ekf):
        """Test state retrieval."""
        ekf.initialize(
            pos=np.array([1, 2, -5]),
            vel=np.array([0.5, -0.3, 0.1]),
            timestamp=10.0,
        )

        state = ekf.get_state()

        assert 'pos' in state
        assert 'vel' in state
        assert 'quat' in state
        assert 'euler' in state
        assert 'pos_cov' in state
        assert 'vel_cov' in state
        assert state['timestamp'] == 10.0

    def test_px4_param_creation(self):
        """Test creation from PX4 parameters."""
        px4_params = {
            'EKF2_ACC_NOISE': 0.05,
            'EKF2_GYR_NOISE': 0.005,
            'IMU_RATE': 250.0,
        }

        ekf = create_ekf2_from_px4_params(px4_params)

        assert ekf.config.accel_noise == 0.05
        assert ekf.config.gyro_noise == 0.005
        assert ekf.config.imu_rate == 250.0


class TestDataCollector:
    """Test Simulation Data Collector."""

    @pytest.fixture
    def config(self, tmp_path):
        return DataCollectorConfig(
            output_dir=str(tmp_path / "dataset"),
            sequence_length=5,
            max_sequences=2,
            pattern_types=["hover", "circle"],
            lighting_conditions=["bright"],
            texture_types=["high"],
            pattern_duration=1.0,
        )

    def test_config_creation(self, config):
        """Test config initialization."""
        assert config.output_dir.endswith("dataset")
        assert config.pattern_types == ["hover", "circle"]

    def test_sequence_data_creation(self):
        """Test SequenceData dataclass."""
        seq = SequenceData(
            sequence_id="test_seq",
            timestamp=time.time(),
            pattern="hover",
            lighting="bright",
            texture="high",
        )

        assert seq.sequence_id == "test_seq"
        assert len(seq.image_files) == 0

    def test_camera_matrix_creation(self):
        """Test camera matrix helper."""
        K = create_camera_matrix(400, 400, 320, 240)
        assert K.shape == (3, 3)
        assert K[0, 0] == 400
        assert K[1, 1] == 400

    def test_training_split(self, tmp_path):
        """Test train/val/test split creation."""
        # Create fake dataset index
        dataset_path = tmp_path / "dataset"
        dataset_path.mkdir()

        index = {
            'sequences': [
                {'sequence_id': f'seq_{i:03d}'} for i in range(10)
            ]
        }
        with open(dataset_path / "dataset_index.json", 'w') as f:
            json.dump(index, f)

        splits = create_training_split(str(dataset_path))

        assert 'train' in splits
        assert 'val' in splits
        assert 'test' in splits
        assert len(splits['train']) + len(splits['val']) + len(splits['test']) == 10


class TestIntegration:
    """Integration tests for Non-GPS pipeline."""

    @pytest.mark.skipif(not TORCH_AVAILABLE, reason="torch not installed")
    def test_vio_to_ekf_pipeline(self):
        """Test VIO output feeding into EKF."""
        # This would test the full pipeline
        # For now, verify components can be instantiated together
        vio_config = VIOConfig(
            image_height=128,
            image_width=256,
            cnn_channels=[16, 32],
            cnn_kernel_sizes=[3, 3],
            cnn_strides=[2, 2],
            lstm_hidden_size=128,
        )
        vio_model = VIONetwork(vio_config)

        ekf_config = EKF2Config()
        ekf = EKF2Fusion(ekf_config)
        ekf.initialize()

        flow_config = OpticalFlowConfig()
        flow_fusion = OpticalFlowFusion(flow_config)

        assert vio_model is not None
        assert ekf is not None
        assert flow_fusion is not None

    def test_optical_flow_to_ekf_fusion(self):
        """Test optical flow velocity fused into EKF."""
        ekf = EKF2Fusion(EKF2Config())
        ekf.initialize(
            pos=np.array([0, 0, -10]),
            vel=np.array([1.0, 0.0, 0.0]),
        )

        flow_fusion = OpticalFlowFusion(OpticalFlowConfig())

        # Simulate flow measurement - small delta to stay within threshold
        flow_vel = np.array([1.05, 0.02, 0.0])
        flow_conf = 0.9

        ekf.update_optical_flow(flow_vel, timestamp=0.1)

        state = ekf.get_state()
        # Velocity should be influenced by flow
        assert abs(state['vel'][0] - 1.05) < 0.3