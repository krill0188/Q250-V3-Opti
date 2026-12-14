"""다이브 궤적 핵심 데이터 모델"""

from dataclasses import dataclass, field
from typing import List, Optional, Literal
import numpy as np
from numpy.typing import NDArray


@dataclass
class TrajectoryPoint:
    """단일 궤적 포인트"""
    position: NDArray[np.float64]      # (3,) NED [m] - North, East, Down
    velocity: NDArray[np.float64]      # (3,) [m/s]
    acceleration: NDArray[np.float64]  # (3,) [m/s²]
    yaw: float                         # [rad] 헤딩 (North=0, East=+π/2)
    timestamp: float                   # [s] 단조 증가
    
    def __post_init__(self):
        # 배열 형태 검증
        for arr in [self.position, self.velocity, self.acceleration]:
            if arr.shape != (3,):
                raise ValueError(f"Expected shape (3,), got {arr.shape}")
            if arr.dtype != np.float64:
                object.__setattr__(self, arr.__name__, arr.astype(np.float64))


@dataclass
class DiveTrajectory:
    """완전한 다이브 궤적"""
    points: List[TrajectoryPoint]
    method: Literal["MPC", "LUT", "GEOMETRIC"]
    constraints_satisfied: bool
    pullup_index: int                  # 풀업 시작 포인트 인덱스
    generation_time_ms: float          # 생성 소요 시간
    
    def __len__(self) -> int:
        return len(self.points)
    
    def get_duration(self) -> float:
        """총 궤적 시간"""
        if not self.points:
            return 0.0
        return self.points[-1].timestamp - self.points[0].timestamp
    
    def get_point_at_time(self, t: float) -> Optional[TrajectoryPoint]:
        """시간 t에 해당하는 포인트 보간"""
        if not self.points:
            return None
        if t <= self.points[0].timestamp:
            return self.points[0]
        if t >= self.points[-1].timestamp:
            return self.points[-1]
        
        # 이진 탐색으로 구간 찾기
        left, right = 0, len(self.points) - 1
        while left < right:
            mid = (left + right) // 2
            if self.points[mid].timestamp < t:
                left = mid + 1
            else:
                right = mid
        
        # 선형 보간
        if left == 0:
            return self.points[0]
        p0, p1 = self.points[left - 1], self.points[left]
        alpha = (t - p0.timestamp) / (p1.timestamp - p0.timestamp)
        
        return TrajectoryPoint(
            position=p0.position + alpha * (p1.position - p0.position),
            velocity=p0.velocity + alpha * (p1.velocity - p0.velocity),
            acceleration=p0.acceleration + alpha * (p1.acceleration - p0.acceleration),
            yaw=p0.yaw + alpha * (p1.yaw - p0.yaw),
            timestamp=t
        )


@dataclass
class DiveCommand:
    """다이브 실행 명령"""
    action: Literal["START", "ABORT", "PULLUP_NOW"]
    target_alt: float                  # 진입 고도 [m]
    dive_angle_deg: float              # 다이브 각도 [deg, 0-80]
    dive_speed_mps: float              # 목표 속도 [m/s]
    pullup_alt: float = 30.0           # 풀업 고도 [m]
    pattern: Optional[str] = None      # 기만 패턴명
    pattern_params: dict = field(default_factory=dict)
    target_id: str = "drone_1"


@dataclass
class DiveStatus:
    """다이브 상태 피드백"""
    state: Literal["IDLE", "DIVE_ENTRY", "DIVE_EXECUTE", "PULLUP", "RECOVERY", "EMERGENCY"]
    current_alt: float
    target_alt: float
    dive_angle_deg: float
    current_speed_mps: float
    trajectory_method: Literal["MPC", "LUT", "GEOMETRIC"]
    active_pattern: Optional[str]
    pullup_triggered: bool
    time_to_pullup: float
    constraints_ok: bool


@dataclass
class VehicleState:
    """기체 상태 (센서/추정 융합)"""
    position: NDArray[np.float64]      # NED [m]
    velocity: NDArray[np.float64]      # [m/s]
    attitude: NDArray[np.float64]      # [roll, pitch, yaw] [rad]
    angular_velocity: NDArray[np.float64]  # [rad/s]
    timestamp: float
    lidar_forward: Optional[float] = None  # 전방 라이다 거리 [m]
    battery_pct: float = 100.0
    
    @property
    def altitude(self) -> float:
        """고도 (Down이 양수이므로 음수)"""
        return -self.position[2]
    
    @property
    def speed(self) -> float:
        return float(np.linalg.norm(self.velocity))
    
    @property
    def vertical_speed(self) -> float:
        return float(self.velocity[2])  # Down 양수