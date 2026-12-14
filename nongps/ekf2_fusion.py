"""EKF2 Fusion for VIO + Optical Flow + IMU

Implements an Extended Kalman Filter for fusing visual-inertial odometry,
optical flow velocity, and IMU measurements for robust GPS-denied navigation.

State vector (21 dims):
  - Position (3): x, y, z in NED frame
  - Velocity (3): vx, vy, vz in body frame
  - Orientation (4): quaternion (w, x, y, z)
  - Accel bias (3): IMU accelerometer bias
  - Gyro bias (3): IMU gyroscope bias
  - Flow bias (2): Optical flow velocity bias (vx, vy)
  - Scale factor (1): Visual scale factor
  - Gravity (1): Local gravity magnitude
"""

import math
from dataclasses import dataclass, field
from typing import List, Tuple, Optional, Dict, Any
import numpy as np
from numpy.linalg import inv, det
from scipy.linalg import block_diag


@dataclass
class EKF2Config:
    """Configuration for EKF2 fusion."""

    # Process noise
    accel_noise: float = 0.01      # m/s^2/sqrt(Hz)
    gyro_noise: float = 0.001      # rad/s/sqrt(Hz)
    accel_bias_noise: float = 0.0001  # m/s^2/sqrt(Hz)
    gyro_bias_noise: float = 0.00001  # rad/s/sqrt(Hz)
    flow_bias_noise: float = 0.001    # m/s/sqrt(Hz)
    scale_factor_noise: float = 0.0001
    gravity_noise: float = 0.0001

    # Measurement noise
    vio_pos_noise: float = 0.05     # m
    vio_vel_noise: float = 0.05     # m/s
    vio_att_noise: float = 0.01     # rad
    flow_vel_noise: float = 0.1     # m/s
    imu_rate: float = 200.0         # Hz

    # Initial covariances
    init_pos_cov: float = 1.0
    init_vel_cov: float = 0.1
    init_att_cov: float = 0.01
    init_bias_cov: float = 0.01

    # Mahalanobis distance threshold for outlier rejection
    mahalanobis_threshold: float = 9.0  # 3-sigma for 2D

    # Numerical stability
    min_eigenvalue: float = 1e-12

    def __post_init__(self):
        assert self.imu_rate > 0
        assert self.mahalanobis_threshold > 0


@dataclass
class FusionState:
    """EKF2 state estimate."""
    # State vector (21)
    # [pos(3), vel(3), quat(4), accel_bias(3), gyro_bias(3), flow_bias(2), scale(1), gravity(1)]
    x: np.ndarray

    # Covariance matrix (21x21)
    P: np.ndarray

    # Timestamp
    timestamp: float = 0.0

    # Status
    initialized: bool = False
    last_imu_time: float = 0.0

    @property
    def pos(self) -> np.ndarray:
        return self.x[0:3]

    @property
    def vel(self) -> np.ndarray:
        return self.x[3:6]

    @property
    def quat(self) -> np.ndarray:
        return self.x[6:10]

    @property
    def accel_bias(self) -> np.ndarray:
        return self.x[10:13]

    @property
    def gyro_bias(self) -> np.ndarray:
        return self.x[13:16]

    @property
    def flow_bias(self) -> np.ndarray:
        return self.x[16:18]

    @property
    def scale(self) -> float:
        return self.x[18]

    @property
    def gravity(self) -> float:
        return self.x[19]

    def set_pos(self, val: np.ndarray):
        self.x[0:3] = val

    def set_vel(self, val: np.ndarray):
        self.x[3:6] = val

    def set_quat(self, val: np.ndarray):
        self.x[6:10] = val / np.linalg.norm(val)

    def set_accel_bias(self, val: np.ndarray):
        self.x[10:13] = val

    def set_gyro_bias(self, val: np.ndarray):
        self.x[13:16] = val

    def set_flow_bias(self, val: np.ndarray):
        self.x[16:18] = val

    def set_scale(self, val: float):
        self.x[18] = val

    def set_gravity(self, val: float):
        self.x[19] = val


class EKF2Fusion:
    """
    Extended Kalman Filter for VIO + Optical Flow + IMU fusion.

    Predict: IMU propagation at high rate (200Hz)
    Update: VIO pose (10-30Hz), Optical Flow velocity (30-60Hz)
    """

    def __init__(self, config: EKF2Config = None):
        self.config = config or EKF2Config()
        self.state: Optional[FusionState] = None
        self.dt_imu = 1.0 / self.config.imu_rate

        # Gravity vector in NED
        self.g_ned = np.array([0.0, 0.0, 9.81])

    def initialize(
        self,
        pos: np.ndarray = None,
        vel: np.ndarray = None,
        quat: np.ndarray = None,
        timestamp: float = 0.0,
    ):
        """Initialize filter state."""
        n = 21
        x = np.zeros(n)
        P = np.eye(n)

        # Position
        if pos is not None:
            x[0:3] = pos
        P[0:3, 0:3] = self.config.init_pos_cov * np.eye(3)

        # Velocity
        if vel is not None:
            x[3:6] = vel
        P[3:6, 3:6] = self.config.init_vel_cov * np.eye(3)

        # Quaternion
        if quat is not None:
            x[6:10] = quat / np.linalg.norm(quat)
        else:
            x[6] = 1.0  # w=1, identity quaternion
        P[6:10, 6:10] = self.config.init_att_cov * np.eye(4)

        # Biases
        P[10:16, 10:16] = self.config.init_bias_cov * np.eye(6)

        # Flow bias
        P[16:18, 16:18] = 0.01 * np.eye(2)

        # Scale factor
        x[18] = 1.0
        P[18, 18] = 0.01

        # Gravity
        x[19] = 9.81
        P[19, 19] = 0.01

        # Pad to 21
        x[20] = 0.0  # Unused
        P[20, 20] = 1.0

        self.state = FusionState(x=x, P=P, timestamp=timestamp, initialized=True)
        self.state.last_imu_time = timestamp

    def predict(self, imu_meas: Dict[str, np.ndarray], dt: float = None):
        """
        Predict step: propagate state using IMU measurements.

        Args:
            imu_meas: Dict with 'accel' (3), 'gyro' (3) in body frame
            dt: Time step (uses default if None)
        """
        if self.state is None or not self.state.initialized:
            return

        dt = dt or self.dt_imu
        x = self.state.x
        P = self.state.P

        # Extract measurements
        accel_meas = imu_meas['accel'] - x[10:13]  # Remove bias
        gyro_meas = imu_meas['gyro'] - x[13:16]    # Remove bias

        # Current orientation
        q = x[6:10]
        R = self._quat_to_rotmat(q)

        # Position update: p = p + v*dt + 0.5*a*dt^2
        # Acceleration in NED: a_ned = R * a_body + g_ned
        a_ned = R @ accel_meas + np.array([0, 0, -x[19]])  # NED gravity is negative Z
        x[0:3] += x[3:6] * dt + 0.5 * a_ned * dt**2

        # Velocity update: v = v + a*dt
        x[3:6] += a_ned * dt

        # Quaternion update: q = q * exp(0.5 * omega * dt)
        omega = np.zeros(4)
        omega[1:] = gyro_meas
        dq = self._quat_exp(0.5 * omega * dt)
        x[6:10] = self._quat_mult(q, dq)
        x[6:10] /= np.linalg.norm(x[6:10])

        # Biases, scale, gravity remain constant (random walk handled in process noise)

        # Compute Jacobian F
        F = self._compute_jacobian_F(x, accel_meas, gyro_meas, dt)

        # Process noise Q
        Q = self._compute_process_noise_Q(dt)

        # Covariance propagation: P = F P F^T + Q
        P = F @ P @ F.T + Q

        # Ensure symmetry and positive definiteness
        P = 0.5 * (P + P.T)
        eigvals = np.linalg.eigvalsh(P)
        if np.min(eigvals) < self.config.min_eigenvalue:
            P += (self.config.min_eigenvalue - np.min(eigvals)) * np.eye(21)

        self.state.x = x
        self.state.P = P
        self.state.timestamp += dt
        self.state.last_imu_time += dt

    def update_vio(
        self,
        pos: np.ndarray,
        vel: np.ndarray,
        quat: np.ndarray,
        timestamp: float,
        pos_cov: np.ndarray = None,
        vel_cov: np.ndarray = None,
        att_cov: np.ndarray = None,
    ):
        """
        Update step with VIO pose measurement.

        Args:
            pos: Position measurement (3) in NED
            vel: Velocity measurement (3) in body frame
            quat: Quaternion measurement (4)
            timestamp: Measurement timestamp
            pos_cov: Position covariance (3x3)
            vel_cov: Velocity covariance (3x3)
            att_cov: Attitude covariance (3x3) - for rotation vector
        """
        if self.state is None or not self.state.initialized:
            return

        # Propagate to measurement time if needed
        dt = timestamp - self.state.timestamp
        if dt > 1e-3:
            # Would need IMU buffer for proper propagation
            # For now, assume measurement at current time
            pass

        x = self.state.x
        P = self.state.P

        # Measurement model: h(x) = [pos, vel, quat]
        # H matrix (9 x 21)
        H = np.zeros((9, 21))
        H[0:3, 0:3] = np.eye(3)           # Position
        H[3:6, 3:6] = np.eye(3)           # Velocity
        # Quaternion measurement: need error quaternion
        # Use rotation vector (3) for update
        H[6:9, 6:10] = self._quat_to_rotvec_jacobian(x[6:10])  # 3x4

        # Measurement vector
        z = np.zeros(9)
        z[0:3] = pos
        z[3:6] = vel

        # Convert quaternion to rotation vector for residual
        q_meas = quat / np.linalg.norm(quat)
        q_err = self._quat_mult(self._quat_inv(q_meas), x[6:10])
        rotvec = self._quat_to_rotvec(q_err)
        z[6:9] = rotvec

        # Measurement noise R
        if pos_cov is None:
            pos_cov = self.config.vio_pos_noise**2 * np.eye(3)
        if vel_cov is None:
            vel_cov = self.config.vio_vel_noise**2 * np.eye(3)
        if att_cov is None:
            att_cov = self.config.vio_att_noise**2 * np.eye(3)

        R = block_diag(pos_cov, vel_cov, att_cov)

        # Innovation
        h_x = np.zeros(9)
        h_x[0:3] = x[0:3]
        h_x[3:6] = x[3:6]
        h_x[6:9] = np.zeros(3)  # Expected rotation vector is zero

        y = z - h_x

        # Mahalanobis distance check
        S = H @ P @ H.T + R
        mahal = y.T @ np.linalg.inv(S) @ y
        if mahal > self.config.mahalanobis_threshold:
            # Outlier - reject update
            return

        # Kalman gain
        K = P @ H.T @ np.linalg.inv(S)

        # State update
        x_new = x + K @ y

        # Quaternion correction: need to handle properly
        # Update position and velocity directly
        x[0:3] = x_new[0:3]
        x[3:6] = x_new[3:6]
        # Attitude update via error quaternion
        dq = self._rotvec_to_quat(x_new[6:9])
        x[6:10] = self._quat_mult(x[6:10], dq)
        x[6:10] /= np.linalg.norm(x[6:10])

        # Bias, scale, gravity updates
        x[10:] = x_new[10:]

        # Covariance update
        I = np.eye(21)
        P = (I - K @ H) @ P
        P = 0.5 * (P + P.T)

        self.state.x = x
        self.state.P = P
        self.state.timestamp = timestamp

    def update_optical_flow(
        self,
        velocity: np.ndarray,
        timestamp: float,
        cov: np.ndarray = None,
    ):
        """
        Update step with optical flow velocity measurement.

        Args:
            velocity: Velocity measurement (3) in body frame
            timestamp: Measurement timestamp
            cov: Velocity covariance (3x3)
        """
        if self.state is None or not self.state.initialized:
            return

        dt = timestamp - self.state.timestamp
        if dt > 1e-3:
            pass  # Would need propagation

        x = self.state.x
        P = self.state.P

        # Measurement: body velocity + flow bias
        H = np.zeros((3, 21))
        H[0:3, 3:6] = np.eye(3)          # Velocity
        H[0:2, 16:18] = np.eye(2)        # Flow bias (vx, vy)

        z = velocity
        z[0:2] -= x[16:18]  # Subtract flow bias

        if cov is None:
            cov = self.config.flow_vel_noise**2 * np.eye(3)

        R = cov

        # Expected measurement
        h_x = x[3:6]
        h_x[0:2] += x[16:18]

        y = z - h_x

        S = H @ P @ H.T + R
        mahal = y.T @ np.linalg.inv(S) @ y
        if mahal > self.config.mahalanobis_threshold:
            return

        K = P @ H.T @ np.linalg.inv(S)
        x_new = x + K @ y

        # Update velocity and flow bias
        x[3:6] = x_new[3:6]
        x[16:18] = x_new[16:18]

        P = (np.eye(21) - K @ H) @ P
        P = 0.5 * (P + P.T)

        self.state.x = x
        self.state.P = P
        self.state.timestamp = timestamp

    def get_state(self) -> Dict[str, Any]:
        """Get current state estimate with covariances."""
        if self.state is None:
            return {}

        x = self.state.x
        P = self.state.P

        return {
            'pos': x[0:3].copy(),
            'vel': x[3:6].copy(),
            'quat': x[6:10].copy(),
            'euler': self._quat_to_euler(x[6:10]),
            'accel_bias': x[10:13].copy(),
            'gyro_bias': x[13:16].copy(),
            'flow_bias': x[16:18].copy(),
            'scale': float(x[18]),
            'gravity': float(x[19]),
            'pos_cov': P[0:3, 0:3].copy(),
            'vel_cov': P[3:6, 3:6].copy(),
            'att_cov': P[6:9, 6:9].copy(),
            'timestamp': self.state.timestamp,
            'initialized': self.state.initialized,
        }

    # --- Helper functions ---

    def _quat_to_rotmat(self, q: np.ndarray) -> np.ndarray:
        """Quaternion to rotation matrix (body to NED)."""
        w, x, y, z = q
        return np.array([
            [1 - 2*y*y - 2*z*z, 2*x*y - 2*w*z, 2*x*z + 2*w*y],
            [2*x*y + 2*w*z, 1 - 2*x*x - 2*z*z, 2*y*z - 2*w*x],
            [2*x*z - 2*w*y, 2*y*z + 2*w*x, 1 - 2*x*x - 2*y*y],
        ])

    def _quat_mult(self, q1: np.ndarray, q2: np.ndarray) -> np.ndarray:
        """Quaternion multiplication."""
        w1, x1, y1, z1 = q1
        w2, x2, y2, z2 = q2
        return np.array([
            w1*w2 - x1*x2 - y1*y2 - z1*z2,
            w1*x2 + x1*w2 + y1*z2 - z1*y2,
            w1*y2 - x1*z2 + y1*w2 + z1*x2,
            w1*z2 + x1*y2 - y1*x2 + z1*w2,
        ])

    def _quat_inv(self, q: np.ndarray) -> np.ndarray:
        """Quaternion inverse."""
        return np.array([q[0], -q[1], -q[2], -q[3]])

    def _quat_exp(self, v: np.ndarray) -> np.ndarray:
        """Exponential map for quaternion (from omega*dt)."""
        # v = [0, omega_x, omega_y, omega_z] * 0.5
        norm = np.linalg.norm(v[1:])
        if norm < 1e-10:
            return np.array([1.0, 0.0, 0.0, 0.0])
        half_angle = norm
        return np.array([
            np.cos(half_angle),
            v[1] * np.sin(half_angle) / norm,
            v[2] * np.sin(half_angle) / norm,
            v[3] * np.sin(half_angle) / norm,
        ])

    def _quat_to_rotvec(self, q: np.ndarray) -> np.ndarray:
        """Quaternion to rotation vector."""
        w, x, y, z = q
        norm = np.sqrt(x*x + y*y + z*z)
        if norm < 1e-10:
            return np.zeros(3)
        angle = 2 * np.arctan2(norm, w)
        return np.array([x, y, z]) * angle / norm

    def _rotvec_to_quat(self, rv: np.ndarray) -> np.ndarray:
        """Rotation vector to quaternion."""
        angle = np.linalg.norm(rv)
        if angle < 1e-10:
            return np.array([1.0, 0.0, 0.0, 0.0])
        axis = rv / angle
        return np.array([
            np.cos(angle / 2),
            axis[0] * np.sin(angle / 2),
            axis[1] * np.sin(angle / 2),
            axis[2] * np.sin(angle / 2),
        ])

    def _quat_to_euler(self, q: np.ndarray) -> np.ndarray:
        """Quaternion to Euler angles (roll, pitch, yaw)."""
        w, x, y, z = q
        # Roll (x-axis)
        roll = np.arctan2(2*(w*x + y*z), 1 - 2*(x*x + y*y))
        # Pitch (y-axis)
        pitch = np.arcsin(np.clip(2*(w*y - z*x), -1, 1))
        # Yaw (z-axis)
        yaw = np.arctan2(2*(w*z + x*y), 1 - 2*(y*y + z*z))
        return np.array([roll, pitch, yaw])

    def _quat_to_rotvec_jacobian(self, q: np.ndarray) -> np.ndarray:
        """Jacobian of rotation vector w.r.t quaternion."""
        # Simplified: returns 3x4 matrix
        w, x, y, z = q
        norm = np.sqrt(x*x + y*y + z*z)
        if norm < 1e-10:
            return np.zeros((3, 4))
        angle = 2 * np.arctan2(norm, w)
        # Derivative of rotvec wrt quaternion
        # This is a simplified approximation
        J = np.zeros((3, 4))
        J[:, 1:] = np.eye(3) * angle / norm
        return J

    def _compute_jacobian_F(
        self,
        x: np.ndarray,
        accel: np.ndarray,
        gyro: np.ndarray,
        dt: float,
    ) -> np.ndarray:
        """Compute state transition Jacobian F."""
        n = 21
        F = np.eye(n)

        q = x[6:10]
        R = self._quat_to_rotmat(q)

        # Position depends on velocity
        F[0:3, 3:6] = np.eye(3) * dt

        # Position depends on orientation (through acceleration)
        # d(pos)/d(quat) = 0.5 * dt^2 * d(R*a)/d(quat)
        # Simplified: ignore for now (small effect)

        # Velocity depends on orientation
        F[3:6, 6:10] = self._dR_a_dq(R, accel) * dt

        # Velocity depends on gravity
        F[3:6, 19] = np.array([0, 0, -1]) * dt  # NED gravity

        # Quaternion depends on gyro
        # dq/dt = 0.5 * q * omega
        # Discretized: dq = 0.5 * q * omega * dt
        # Jacobian wrt quaternion
        F[6:10, 6:10] = self._quat_jacobian(gyro, dt)

        # Quaternion depends on gyro bias
        # dq/d(bias) = -0.5 * Omega(q) * dt where Omega is 4x3
        F[6:10, 13:16] = -0.5 * self._quat_omega_matrix_4x3(gyro) * dt

        # Biases are random walk (identity)

        return F

    def _dR_a_dq(self, R: np.ndarray, a: np.ndarray) -> np.ndarray:
        """Derivative of R*a w.r.t quaternion (3x4)."""
        # Simplified approximation
        w, x, y, z = 1, 0, 0, 0  # Placeholder
        return np.zeros((3, 4))

    def _quat_jacobian(self, gyro: np.ndarray, dt: float) -> np.ndarray:
        """Jacobian of quaternion update w.r.t quaternion."""
        wx, wy, wz = gyro
        return np.array([
            [1, -wx*dt/2, -wy*dt/2, -wz*dt/2],
            [wx*dt/2, 1, wz*dt/2, -wy*dt/2],
            [wy*dt/2, -wz*dt/2, 1, wx*dt/2],
            [wz*dt/2, wy*dt/2, -wx*dt/2, 1],
        ])

    def _quat_omega_matrix(self, omega: np.ndarray) -> np.ndarray:
        """Omega matrix for quaternion derivative (4x4)."""
        wx, wy, wz = omega
        return np.array([
            [0, -wx, -wy, -wz],
            [wx, 0, wz, -wy],
            [wy, -wz, 0, wx],
            [wz, wy, -wx, 0],
        ])

    def _quat_omega_matrix_4x3(self, omega: np.ndarray) -> np.ndarray:
        """Omega matrix for quaternion derivative w.r.t. gyro bias (4x3)."""
        wx, wy, wz = omega
        return np.array([
            [-wx, -wy, -wz],
            [wx, -wz, wy],
            [wy, wz, -wx],
            [wz, -wy, wx],
        ])

    def _compute_process_noise_Q(self, dt: float) -> np.ndarray:
        """Compute process noise covariance Q."""
        n = 21
        Q = np.zeros((n, n))

        # Position noise from accel
        q_acc = self.config.accel_noise**2 * dt**3 / 3
        q_vel = self.config.accel_noise**2 * dt
        q_vel_cross = self.config.accel_noise**2 * dt**2 / 2

        # Velocity noise
        Q[0:3, 0:3] = q_acc * np.eye(3)
        Q[3:6, 3:6] = q_vel * np.eye(3)
        Q[0:3, 3:6] = Q[3:6, 0:3] = q_vel_cross * np.eye(3)

        # Attitude noise from gyro
        q_att = self.config.gyro_noise**2 * dt
        Q[6:10, 6:10] = q_att * np.eye(4)

        # Bias random walk
        Q[10:13, 10:13] = self.config.accel_bias_noise**2 * dt * np.eye(3)
        Q[13:16, 13:16] = self.config.gyro_bias_noise**2 * dt * np.eye(3)
        Q[16:18, 16:18] = self.config.flow_bias_noise**2 * dt * np.eye(2)
        Q[18, 18] = self.config.scale_factor_noise**2 * dt
        Q[19, 19] = self.config.gravity_noise**2 * dt

        return Q


def create_ekf2_from_px4_params(px4_params: Dict[str, float]) -> EKF2Fusion:
    """Create EKF2Fusion with PX4-compatible parameters."""
    config = EKF2Config(
        accel_noise=px4_params.get('EKF2_ACC_NOISE', 0.01),
        gyro_noise=px4_params.get('EKF2_GYR_NOISE', 0.001),
        accel_bias_noise=px4_params.get('EKF2_ACC_BIAS_PNOISE', 0.0001),
        gyro_bias_noise=px4_params.get('EKF2_GYR_BIAS_PNOISE', 0.00001),
        imu_rate=px4_params.get('IMU_RATE', 200.0),
    )
    return EKF2Fusion(config)