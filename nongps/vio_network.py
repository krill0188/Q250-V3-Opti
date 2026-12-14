"""VIO Network - DeepVO Style Visual-Inertial Odometry

Implements a CNN+LSTM network for pose regression from monocular/stereo image sequences
fused with IMU measurements. Based on "DeepVO: Towards End-to-End Visual Odometry with
Deep Recurrent Convolutional Neural Networks" (Wang et al., 2017) extended for IMU fusion.
"""

import math
from dataclasses import dataclass, field
from typing import List, Tuple, Optional, Dict, Any
import numpy as np

# Conditional torch import
try:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F
    TORCH_AVAILABLE = True
except ImportError:
    torch = None
    nn = None
    F = None
    TORCH_AVAILABLE = False


@dataclass
class VIOConfig:
    """Configuration for VIO network."""
    # Input dimensions
    image_height: int = 256
    image_width: int = 512
    sequence_length: int = 5  # Number of frames in sequence
    imu_dim: int = 6  # accel(3) + gyro(3)

    # CNN backbone
    cnn_channels: List[int] = field(default_factory=lambda: [32, 64, 128, 256, 512])
    cnn_kernel_sizes: List[int] = field(default_factory=lambda: [7, 5, 3, 3, 3])
    cnn_strides: List[int] = field(default_factory=lambda: [2, 2, 2, 2, 2])

    # LSTM
    lstm_hidden_size: int = 1024
    lstm_num_layers: int = 2
    lstm_dropout: float = 0.5

    # Output
    pose_dim: int = 6  # tx, ty, tz, rx, ry, rz

    # Training
    learning_rate: float = 1e-4
    weight_decay: float = 1e-5
    loss_beta: float = 0.1  # Weight for rotation loss vs translation

    def __post_init__(self):
        assert len(self.cnn_channels) == len(self.cnn_kernel_sizes) == len(self.cnn_strides)


# Only define torch-dependent classes if torch is available
if TORCH_AVAILABLE:

    class Flatten(nn.Module):
        """Flatten layer for CNN to LSTM transition. Flattens spatial dimensions."""
        def forward(self, x):
            return x.view(x.size(0), -1)


    class VIONetwork(nn.Module):
        """
        DeepVO-style Visual-Inertial Odometry Network.

        Architecture:
        1. CNN Backbone: Feature extraction from image pairs (t, t+1)
        2. IMU Encoder: Process IMU sequence
        3. Fusion: Concatenate visual + IMU features
        4. LSTM: Temporal modeling
        5. Pose Regressor: 6-DoF pose prediction

        Input: (B, seq_len, 2, C, H, W) for stereo or (B, seq_len, C, H, W) for mono + IMU
        Output: (B, seq_len-1, 6) relative poses
        """

        def __init__(self, config: VIOConfig = None):
            super().__init__()
            self.config = config or VIOConfig()

            # CNN Backbone for image pairs
            self.cnn = self._build_cnn()

            # IMU Encoder
            self.imu_encoder = nn.Sequential(
                nn.Linear(self.config.imu_dim, 128),
                nn.ReLU(inplace=True),
                nn.Linear(128, 256),
                nn.ReLU(inplace=True),
                nn.Linear(256, 512),
            )

            # Calculate CNN output feature size
            self.cnn_output_dim = self._compute_cnn_output_dim()

            # Fusion layer
            fusion_input_dim = self.cnn_output_dim + 512  # CNN + IMU features
            self.fusion = nn.Sequential(
                nn.Linear(fusion_input_dim, 1024),
                nn.ReLU(inplace=True),
                nn.Dropout(self.config.lstm_dropout),
            )

            # LSTM for temporal modeling
            self.lstm = nn.LSTM(
                input_size=1024,
                hidden_size=self.config.lstm_hidden_size,
                num_layers=self.config.lstm_num_layers,
                dropout=self.config.lstm_dropout if self.config.lstm_num_layers > 1 else 0,
                batch_first=True,
            )

            # Pose regressor
            self.pose_regressor = nn.Sequential(
                nn.Linear(self.config.lstm_hidden_size, 512),
                nn.ReLU(inplace=True),
                nn.Dropout(0.5),
                nn.Linear(512, 256),
                nn.ReLU(inplace=True),
                nn.Linear(256, self.config.pose_dim),
            )

            # Initialize weights
            self._init_weights()

        def _build_cnn(self) -> nn.Sequential:
            """Build CNN backbone for feature extraction."""
            layers = []
            in_channels = 6  # Two RGB images concatenated (3+3)

            for i, (out_ch, k, s) in enumerate(zip(
                self.config.cnn_channels,
                self.config.cnn_kernel_sizes,
                self.config.cnn_strides
            )):
                padding = k // 2
                layers.extend([
                    nn.Conv2d(in_channels, out_ch, kernel_size=k, stride=s, padding=padding, bias=False),
                    nn.BatchNorm2d(out_ch),
                    nn.ReLU(inplace=True),
                ])
                in_channels = out_ch

            layers.append(Flatten())
            return nn.Sequential(*layers)

        def _compute_cnn_output_dim(self) -> int:
            """Compute CNN output feature dimension."""
            with torch.no_grad():
                dummy = torch.zeros(1, 6, self.config.image_height, self.config.image_width)
                out = self.cnn(dummy)
                return out.shape[-1]

        def _init_weights(self):
            """Initialize network weights."""
            for m in self.modules():
                if isinstance(m, nn.Conv2d):
                    nn.init.kaiming_normal_(m.weight, mode='fan_out', nonlinearity='relu')
                elif isinstance(m, nn.BatchNorm2d):
                    nn.init.constant_(m.weight, 1)
                    nn.init.constant_(m.bias, 0)
                elif isinstance(m, nn.Linear):
                    nn.init.normal_(m.weight, 0, 0.01)
                    if m.bias is not None:
                        nn.init.constant_(m.bias, 0)
                elif isinstance(m, nn.LSTM):
                    for name, param in m.named_parameters():
                        if 'weight_ih' in name:
                            nn.init.xavier_uniform_(param)
                        elif 'weight_hh' in name:
                            nn.init.orthogonal_(param)
                        elif 'bias' in name:
                            nn.init.constant_(param, 0)

        def forward(
            self,
            images: torch.Tensor,  # (B, seq_len, C, H, W) or (B, seq_len, 2, C, H, W)
            imu: torch.Tensor,     # (B, seq_len, imu_dim)
        ) -> torch.Tensor:
            """
            Forward pass.

            Args:
                images: Image sequence. Shape (B, seq_len, C, H, W) for mono
                        or (B, seq_len, 2, C, H, W) for stereo pairs
                imu: IMU sequence. Shape (B, seq_len, imu_dim)

            Returns:
                poses: Relative poses (B, seq_len-1, 6) [tx, ty, tz, rx, ry, rz]
            """
            batch_size, seq_len = images.shape[:2]

            # Handle stereo or mono input
            if images.dim() == 6:  # (B, seq_len, 2, C, H, W) - stereo
                # Use left camera for temporal flow (like mono), concat consecutive left frames
                left_prev = images[:, :-1, 0]  # (B, seq_len-1, C, H, W)
                left_curr = images[:, 1:, 0]   # (B, seq_len-1, C, H, W)
                img_pairs = torch.cat([left_prev, left_curr], dim=2)  # (B, seq_len-1, 6, H, W)
            else:  # (B, seq_len, C, H, W) - mono
                # Concatenate consecutive frames
                img_pairs = torch.cat([images[:, :-1], images[:, 1:]], dim=2)  # (B, seq_len-1, 6, H, W)

            # Process through CNN
            cnn_input = img_pairs.view(-1, 6, self.config.image_height, self.config.image_width)
            cnn_features = self.cnn(cnn_input)  # (B*(seq_len-1), 1, feat_dim)
            # Squeeze the middle dimension from Flatten layer
            cnn_features = cnn_features.squeeze(1)  # (B*(seq_len-1), feat_dim)
            cnn_features = cnn_features.view(batch_size, seq_len - 1, -1)

            # Process IMU
            imu_pairs = imu[:, :-1]  # (B, seq_len-1, imu_dim)
            imu_features = self.imu_encoder(imu_pairs)  # (B, seq_len-1, 512)

            # Fuse visual and IMU features
            fused = torch.cat([cnn_features, imu_features], dim=-1)  # (B, seq_len-1, cnn_dim+512)
            fused = self.fusion(fused)  # (B, seq_len-1, 1024)

            # LSTM temporal modeling
            lstm_out, _ = self.lstm(fused)  # (B, seq_len-1, hidden_size)

            # Pose regression
            poses = self.pose_regressor(lstm_out)  # (B, seq_len-1, 6)

            return poses

        def predict_single(
            self,
            img_prev: torch.Tensor,  # (1, C, H, W)
            img_curr: torch.Tensor,  # (1, C, H, W)
            imu_prev: torch.Tensor,  # (1, imu_dim)
        ) -> torch.Tensor:
            """
            Predict relative pose for a single frame pair (inference mode).

            Args:
                img_prev: Previous frame
                img_curr: Current frame
                imu_prev: IMU at previous frame

            Returns:
                pose: (1, 6) relative pose
            """
            self.eval()
            with torch.no_grad():
                # Concatenate frames
                img_pair = torch.cat([img_prev, img_curr], dim=1)  # (1, 6, H, W)
                cnn_feat = self.cnn(img_pair)  # (1, 1, feat_dim)

                imu_feat = self.imu_encoder(imu_prev)  # (1, 512)

                # Reshape cnn_feat to 2D for concatenation
                cnn_feat = cnn_feat.squeeze(1)  # (1, feat_dim)

                fused = torch.cat([cnn_feat, imu_feat], dim=-1)  # (1, feat_dim+512)
                fused = self.fusion(fused).unsqueeze(1)  # (1, 1, 1024)

                lstm_out, _ = self.lstm(fused)  # (1, 1, hidden_size)

                pose = self.pose_regressor(lstm_out)  # (1, 1, 6)
                return pose.squeeze(1)  # (1, 6)


    def vio_loss(
        pred_poses: torch.Tensor,
        gt_poses: torch.Tensor,
        beta: float = 0.1,
    ) -> Tuple[torch.Tensor, Dict[str, float]]:
        """
        Compute VIO loss: translation + beta * rotation.

        Args:
            pred_poses: (B, seq_len, 6) predicted poses
            gt_poses: (B, seq_len, 6) ground truth poses
            beta: Weight for rotation loss

        Returns:
            total_loss, loss_dict
        """
        # Translation loss (L2)
        trans_pred = pred_poses[:, :, :3]
        trans_gt = gt_poses[:, :, :3]
        trans_loss = F.mse_loss(trans_pred, trans_gt)

        # Rotation loss (geodesic distance on SO(3))
        rot_pred = pred_poses[:, :, 3:]
        rot_gt = gt_poses[:, :, 3:]

        # Convert axis-angle to rotation matrices for geodesic distance
        def axis_angle_to_rotmat(aa):
            """Convert axis-angle to rotation matrix."""
            angle = torch.norm(aa, dim=-1, keepdim=True)
            axis = aa / (angle + 1e-8)
            # Rodrigues formula
            K = torch.zeros(*aa.shape[:-1], 3, 3, device=aa.device)
            K[..., 0, 1] = -axis[..., 2]
            K[..., 0, 2] = axis[..., 1]
            K[..., 1, 0] = axis[..., 2]
            K[..., 1, 2] = -axis[..., 0]
            K[..., 2, 0] = -axis[..., 1]
            K[..., 2, 1] = axis[..., 0]
            I = torch.eye(3, device=aa.device).expand_as(K)
            R = I + torch.sin(angle).unsqueeze(-1) * K + (1 - torch.cos(angle)).unsqueeze(-1) * (K @ K)
            return R

        R_pred = axis_angle_to_rotmat(rot_pred)
        R_gt = axis_angle_to_rotmat(rot_gt)

        # Geodesic distance: ||log(R_pred^T R_gt)||_F
        R_rel = torch.matmul(R_pred.transpose(-2, -1), R_gt)
        trace = torch.diagonal(R_rel, dim1=-2, dim2=-1).sum(-1)
        cos_angle = torch.clamp((trace - 1) / 2, -1 + 1e-7, 1 - 1e-7)
        angle = torch.acos(cos_angle)
        rot_loss = (angle ** 2).mean()

        total_loss = trans_loss + beta * rot_loss

        return total_loss, {
            'total': total_loss.item(),
            'translation': trans_loss.item(),
            'rotation': rot_loss.item(),
        }


    def load_vio_model(checkpoint_path: str, config: VIOConfig = None) -> VIONetwork:
        """Load VIO model from checkpoint."""
        checkpoint = torch.load(checkpoint_path, map_location='cpu')
        # Use saved config if not provided
        if config is None:
            config = checkpoint.get('config', VIOConfig())
        model = VIONetwork(config)
        model.load_state_dict(checkpoint['model_state_dict'])
        return model


    def save_vio_model(
        model: VIONetwork,
        optimizer: torch.optim.Optimizer,
        epoch: int,
        loss: float,
        checkpoint_path: str,
    ):
        """Save VIO model checkpoint."""
        torch.save({
            'epoch': epoch,
            'model_state_dict': model.state_dict(),
            'optimizer_state_dict': optimizer.state_dict(),
            'loss': loss,
            'config': model.config,
        }, checkpoint_path)


else:
    # Placeholder classes when torch is not available
    class VIONetwork:
        """Placeholder - torch not available."""
        def __init__(self, *args, **kwargs):
            raise ImportError("VIONetwork requires torch. Install with: pip install torch")

    def vio_loss(*args, **kwargs):
        raise ImportError("vio_loss requires torch. Install with: pip install torch")

    def load_vio_model(*args, **kwargs):
        raise ImportError("load_vio_model requires torch. Install with: pip install torch")

    def save_vio_model(*args, **kwargs):
        raise ImportError("save_vio_model requires torch. Install with: pip install torch")