"""SPIRAL_DIVE 패턴 - IR 시커 기만용 등각 나선 하강"""

import numpy as np
from numpy.typing import NDArray
from typing import Dict, Any

from . import DivePattern, register_pattern, PatternParams
from ..trajectory.models import DiveTrajectory, TrajectoryPoint
from ..trajectory.config import DiveConfig


@register_pattern("spiral_dive")
class SpiralDivePattern(DivePattern):
    """
    SPIRAL_DIVE: 등각 나선 하강
    
    - 반경: 50-200m (기본 100m)
    - 턴레이트: 10-30°/s (기본 20°/s)
    - 하강률: 5-15m/s (기본 10m/s)
    - 원심력 유지하며 일정한 나선 하강
    """
    
    def __init__(self, config: DiveConfig = None):
        super().__init__(config)
        self.name = "SPIRAL_DIVE"
    
    def generate(self, base_traj: DiveTrajectory, params: PatternParams) -> DiveTrajectory:
        # 파라미터 추출 (기본값 사용) - config.patterns는 PatternParams 객체
        p = self.config.patterns
        radius = params.params.get('radius_m', p.spiral_radius_m)
        turn_rate = np.deg2rad(params.params.get('turn_rate_dps', p.spiral_turn_rate_dps))
        descent_rate = params.params.get('descent_rate_mps', p.spiral_descent_rate_mps)
        
        # 기본 궤적 포인트 수만큼 나선 오버레이 생성
        n = len(base_traj.points)
        if n < 2:
            return base_traj
        
        # 시간 범위
        t_start = base_traj.points[0].timestamp
        t_end = base_traj.points[-1].timestamp
        t_total = t_end - t_start
        
        spiral_points = []
        
        for i, bp in enumerate(base_traj.points):
            t = bp.timestamp - t_start
            
            # 나선 각도 (시간에 비례)
            theta = turn_rate * t
            
            # 나선 위치 오프셋 (수평면)
            dx = radius * np.cos(theta)
            dy = radius * np.sin(theta)
            
            # 추가 하강 (기본 궤적 하강 + 나선 하강)
            # 기본 궤적의 수직 속도 보존 + 추가 하강률
            extra_descent = descent_rate * t
            
            # 블렌딩: 기본 궤적에 나선 오버레이 합성
            # 위치: 수평 오프셋 추가, 수직 추가 하강
            new_pos = bp.position + np.array([dx, dy, -extra_descent])
            
            # 속도: 접선 속도 추가
            tangential_speed = radius * turn_rate
            vx_add = -tangential_speed * np.sin(theta)
            vy_add = tangential_speed * np.cos(theta)
            vz_add = -descent_rate
            new_vel = bp.velocity + np.array([vx_add, vy_add, vz_add])
            
            # 가속도: 구심 가속도 + 하강 가속도
            centripetal_acc = radius * turn_rate**2
            ax_add = -centripetal_acc * np.cos(theta)
            ay_add = -centripetal_acc * np.sin(theta)
            az_add = 0.0
            new_acc = bp.acceleration + np.array([ax_add, ay_add, az_add])
            
            # 헤딩: 나선 방향 따름
            new_yaw = bp.yaw + theta
            
            spiral_points.append(TrajectoryPoint(
                position=new_pos,
                velocity=new_vel,
                acceleration=new_acc,
                yaw=new_yaw,
                timestamp=bp.timestamp
            ))
        
        return DiveTrajectory(
            points=spiral_points,
            method=base_traj.method,
            constraints_satisfied=base_traj.constraints_satisfied,
            pullup_index=base_traj.pullup_index,
            generation_time_ms=base_traj.generation_time_ms + 1.0
        )