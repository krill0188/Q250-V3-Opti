"""Optical Flow Fusion for VIO Enhancement

Implements sparse/dense optical flow computation and fusion with VIO estimates
for improved robustness in texture-less or high-motion scenarios.
"""

import math
from dataclasses import dataclass
from typing import List, Tuple, Optional, Dict, Any
import numpy as np

# Conditional OpenCV import
try:
    import cv2
    CV2_AVAILABLE = True
except ImportError:
    cv2 = None
    CV2_AVAILABLE = False


@dataclass
class OpticalFlowConfig:
    """Configuration for optical flow fusion."""
    # Flow computation
    flow_method: str = "farneback"  # "farneback", "lucas_kanade", "raft"
    pyramid_levels: int = 3
    window_size: int = 15
    max_flow_magnitude: float = 50.0  # pixels

    # Feature detection (for sparse flow)
    max_features: int = 1000
    quality_level: float = 0.01
    min_distance: float = 10.0
    block_size: int = 7

    # Fusion weights
    flow_weight: float = 0.3  # Weight for flow-based velocity vs VIO
    min_flow_confidence: float = 0.5  # Minimum confidence to use flow
    outlier_threshold: float = 3.0  # Std dev multiplier for outlier rejection

    # Temporal smoothing
    smoothing_window: int = 5
    velocity_decay: float = 0.9

    def __post_init__(self):
        assert self.flow_method in ["farneback", "lucas_kanade", "raft"]
        assert 0 < self.flow_weight < 1


@dataclass
class FlowResult:
    """Optical flow computation result."""
    flow_vectors: np.ndarray  # (N, 2) or (H, W, 2)
    confidence: np.ndarray    # (N,) or (H, W)
    keypoints_prev: np.ndarray  # (N, 2) previous keypoints
    keypoints_curr: np.ndarray  # (N, 2) current keypoints
    status: np.ndarray         # (N,) tracking status (1=success, 0=fail)
    error: np.ndarray          # (N,) tracking error
    method: str
    timestamp: float


class OpticalFlowFusion:
    """
    Optical Flow computation and fusion with VIO.

    Supports:
    - Dense flow (Farneback)
    - Sparse flow (Lucas-Kanade with Shi-Tomasi corners)
    - Fusion with VIO pose estimates for velocity refinement
    """

    def __init__(self, config: OpticalFlowConfig = None):
        if not self._check_cv2():
            raise ImportError("OpticalFlowFusion requires opencv-python. Install with: pip install opencv-python-headless")

        self.config = config or OpticalFlowConfig()
        self.prev_frame: Optional[np.ndarray] = None
        self.prev_keypoints: Optional[np.ndarray] = None
        self.velocity_history: List[np.ndarray] = []

    @staticmethod
    def _check_cv2() -> bool:
        """Check OpenCV availability at runtime."""
        try:
            import cv2
            return True
        except ImportError:
            return False

    def compute_flow(
        self,
        prev_frame: np.ndarray,
        curr_frame: np.ndarray,
        keypoints: Optional[np.ndarray] = None,
    ) -> FlowResult:
        """
        Compute optical flow between two frames.

        Args:
            prev_frame: Previous grayscale frame (H, W)
            curr_frame: Current grayscale frame (H, W)
            keypoints: Optional keypoints to track (N, 2)

        Returns:
            FlowResult with flow vectors and metadata
        """
        if self.config.flow_method == "farneback":
            return self._compute_dense_flow(prev_frame, curr_frame)
        elif self.config.flow_method == "lucas_kanade":
            return self._compute_sparse_flow(prev_frame, curr_frame, keypoints)
        else:
            raise NotImplementedError(f"RAFT not implemented yet")

    def _compute_dense_flow(
        self,
        prev_frame: np.ndarray,
        curr_frame: np.ndarray,
    ) -> FlowResult:
        """Compute dense optical flow using Farneback method."""
        flow = cv2.calcOpticalFlowFarneback(
            prev_frame, curr_frame,
            None,
            pyr_scale=0.5,
            levels=self.config.pyramid_levels,
            winsize=self.config.window_size,
            iterations=3,
            poly_n=5,
            poly_sigma=1.2,
            flags=0
        )

        # Compute magnitude and confidence
        magnitude = np.sqrt(flow[..., 0]**2 + flow[..., 1]**2)
        confidence = np.exp(-magnitude / self.config.max_flow_magnitude)

        # Sample keypoints on grid for sparse representation
        h, w = flow.shape[:2]
        step = max(1, min(h, w) // 30)
        y, x = np.mgrid[step//2:h:step, step//2:w:step]
        keypoints = np.stack([x.ravel(), y.ravel()], axis=1).astype(np.float32)

        # Sample flow at keypoints using bilinear interpolation
        # Convert keypoints to integer indices for simple sampling
        kp_x = keypoints[:, 0].astype(int)
        kp_y = keypoints[:, 1].astype(int)
        # Clip to valid range
        kp_x = np.clip(kp_x, 0, w - 1)
        kp_y = np.clip(kp_y, 0, h - 1)
        flow_vectors = flow[kp_y, kp_x]  # (N, 2)

        conf_values = confidence[kp_y, kp_x]

        return FlowResult(
            flow_vectors=flow_vectors,
            confidence=conf_values,
            keypoints_prev=keypoints,
            keypoints_curr=keypoints + flow_vectors,
            status=(conf_values > self.config.min_flow_confidence).astype(np.uint8),
            error=np.zeros_like(conf_values),
            method="farneback",
            timestamp=0.0,
        )

    def _compute_sparse_flow(
        self,
        prev_frame: np.ndarray,
        curr_frame: np.ndarray,
        keypoints: Optional[np.ndarray] = None,
    ) -> FlowResult:
        """Compute sparse optical flow using Lucas-Kanade."""
        # Detect keypoints if not provided
        if keypoints is None:
            keypoints = cv2.goodFeaturesToTrack(
                prev_frame,
                maxCorners=self.config.max_features,
                qualityLevel=self.config.quality_level,
                minDistance=self.config.min_distance,
                blockSize=self.config.block_size,
            )
            if keypoints is None:
                keypoints = np.array([], dtype=np.float32).reshape(0, 1, 2)
            keypoints = keypoints.reshape(-1, 2).astype(np.float32)

        if len(keypoints) == 0:
            return FlowResult(
                flow_vectors=np.array([]).reshape(0, 2),
                confidence=np.array([]),
                keypoints_prev=np.array([]).reshape(0, 2),
                keypoints_curr=np.array([]).reshape(0, 2),
                status=np.array([]),
                error=np.array([]),
                method="lucas_kanade",
                timestamp=0.0,
            )

        # Track keypoints
        next_keypoints, status, error = cv2.calcOpticalFlowPyrLK(
            prev_frame, curr_frame,
            keypoints.reshape(-1, 1, 2),
            None,
            winSize=(self.config.window_size, self.config.window_size),
            maxLevel=self.config.pyramid_levels,
            criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 0.01),
        )

        # Filter successful tracks
        status = status.ravel()
        error = error.ravel()
        good_prev = keypoints[status == 1]
        good_next = next_keypoints[status == 1].reshape(-1, 2)
        good_error = error[status == 1]

        # Compute flow vectors
        flow_vectors = good_next - good_prev

        # Confidence based on inverse error
        confidence = 1.0 / (1.0 + good_error)

        # Outlier rejection using magnitude
        magnitudes = np.linalg.norm(flow_vectors, axis=1)
        if len(magnitudes) > 10:
            mean_mag = np.mean(magnitudes)
            std_mag = np.std(magnitudes)
            inlier_mask = magnitudes < (mean_mag + self.config.outlier_threshold * std_mag)
            flow_vectors = flow_vectors[inlier_mask]
            confidence = confidence[inlier_mask]
            good_prev = good_prev[inlier_mask]
            good_next = good_next[inlier_mask]
            good_error = good_error[inlier_mask]
            status = status[status == 1][inlier_mask]

        return FlowResult(
            flow_vectors=flow_vectors,
            confidence=confidence,
            keypoints_prev=good_prev,
            keypoints_curr=good_next,
            status=status,
            error=good_error,
            method="lucas_kanade",
            timestamp=0.0,
        )

    def estimate_velocity_from_flow(
        self,
        flow_result: FlowResult,
        camera_matrix: np.ndarray,
        dt: float,
        altitude: float,
    ) -> Tuple[np.ndarray, float]:
        """
        Estimate linear velocity from optical flow.

        Uses the relationship: flow = (f / Z) * (v - (v·n)n) for planar ground
        where f is focal length, Z is altitude, v is velocity, n is ground normal.

        Args:
            flow_result: Optical flow result
            camera_matrix: 3x3 camera intrinsic matrix
            dt: Time delta between frames (seconds)
            altitude: Current altitude above ground (meters)

        Returns:
            velocity: (vx, vy, vz) in body frame (m/s)
            confidence: Fusion confidence [0, 1]
        """
        if len(flow_result.flow_vectors) == 0:
            return np.zeros(3), 0.0

        # Camera intrinsics
        fx = camera_matrix[0, 0]
        fy = camera_matrix[1, 1]
        cx = camera_matrix[0, 2]
        cy = camera_matrix[1, 2]

        # Convert pixel flow to angular velocity
        # flow_pixels / f = angular displacement
        flow_x = flow_result.flow_vectors[:, 0]
        flow_y = flow_result.flow_vectors[:, 1]

        # Normalized image coordinates
        x_norm = (flow_result.keypoints_prev[:, 0] - cx) / fx
        y_norm = (flow_result.keypoints_prev[:, 1] - cy) / fy

        # For forward-facing camera with ground plane assumption:
        # Optical flow due to translation: u = (fx * vx) / Z, v = (fy * vy) / Z
        # (assuming camera optical axis aligned with body Z, ground plane at Z=-altitude)
        Z = altitude

        # Estimate vx, vy from flow
        vx_est = -flow_x * Z / (fx * dt)  # Negative because forward motion creates backward flow
        vy_est = -flow_y * Z / (fy * dt)

        # Weight by confidence
        weights = flow_result.confidence
        vx_weighted = np.average(vx_est, weights=weights)
        vy_weighted = np.average(vy_est, weights=weights)

        # Confidence based on number of inliers and average confidence
        confidence = np.mean(weights) * min(1.0, len(weights) / 50.0)

        return np.array([vx_weighted, vy_weighted, 0.0]), confidence

    def fuse_with_vio(
        self,
        vio_velocity: np.ndarray,      # (3,) VIO estimated velocity
        vio_covariance: np.ndarray,    # (3, 3) VIO velocity covariance
        flow_velocity: np.ndarray,     # (3,) Flow estimated velocity
        flow_confidence: float,        # Flow confidence [0, 1]
    ) -> Tuple[np.ndarray, np.ndarray]:
        """
        Fuse VIO and optical flow velocity estimates using covariance intersection.

        Args:
            vio_velocity: VIO velocity estimate
            vio_covariance: VIO covariance
            flow_velocity: Optical flow velocity estimate
            flow_confidence: Flow confidence

        Returns:
            fused_velocity: (3,) fused velocity
            fused_covariance: (3, 3) fused covariance
        """
        # Flow covariance (inversely proportional to confidence)
        flow_cov = np.eye(3) * (1.0 / max(flow_confidence, 0.01)) * 0.1

        # Covariance intersection (simplified: weighted average with covariance weighting)
        # Optimal fusion: P_fused^-1 = P1^-1 + P2^-1, x_fused = P_fused (P1^-1 x1 + P2^-1 x2)
        vio_prec = np.linalg.inv(vio_covariance + 1e-6 * np.eye(3))
        flow_prec = np.linalg.inv(flow_cov + 1e-6 * np.eye(3))

        fused_prec = vio_prec + self.config.flow_weight * flow_prec
        fused_cov = np.linalg.inv(fused_prec + 1e-6 * np.eye(3))

        fused_vel = fused_cov @ (vio_prec @ vio_velocity + self.config.flow_weight * flow_prec @ flow_velocity)

        return fused_vel, fused_cov

    def update(self, frame: np.ndarray) -> Optional[FlowResult]:
        """
        Update flow with new frame (maintains internal state).

        Args:
            frame: New grayscale frame

        Returns:
            FlowResult if previous frame exists, else None
        """
        if self.prev_frame is not None:
            result = self.compute_flow(self.prev_frame, frame)
            self.prev_frame = frame
            return result
        else:
            self.prev_frame = frame
            return None

    def reset(self):
        """Reset internal state."""
        self.prev_frame = None
        self.prev_keypoints = None
        self.velocity_history = []


def create_camera_matrix(
    fx: float, fy: float, cx: float, cy: float
) -> np.ndarray:
    """Create camera intrinsic matrix."""
    return np.array([
        [fx, 0, cx],
        [0, fy, cy],
        [0, 0, 1]
    ], dtype=np.float32)


def flow_to_velocity(
    flow: np.ndarray,
    keypoints: np.ndarray,
    camera_matrix: np.ndarray,
    dt: float,
    altitude: float,
) -> np.ndarray:
    """
    Convert optical flow to velocity estimate (standalone function).

    Args:
        flow: (N, 2) flow vectors in pixels
        keypoints: (N, 2) keypoint positions
        camera_matrix: 3x3 intrinsic matrix
        dt: Time delta
        altitude: Altitude above ground

    Returns:
        velocity: (3,) velocity estimate
    """
    fx = camera_matrix[0, 0]
    fy = camera_matrix[1, 1]
    cx = camera_matrix[0, 2]
    cy = camera_matrix[1, 2]

    flow_x = flow[:, 0]
    flow_y = flow[:, 1]
    x_norm = (keypoints[:, 0] - cx) / fx
    y_norm = (keypoints[:, 1] - cy) / fy

    Z = altitude
    vx = -flow_x * Z / (fx * dt)
    vy = -flow_y * Z / (fy * dt)

    return np.array([np.mean(vx), np.mean(vy), 0.0])