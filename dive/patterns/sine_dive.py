"""SINE_DIVE 패턴 - 도플러/레이더 기만용 정현파 요잉/피칭"""

import numpy as np
from numpy.typing import NDArray
from typing import Dict, Any

from . import DivePattern, register_pattern, PatternParams
from ..trajectory.models import DiveTrajectory, TrajectoryPoint
from ..trajectory.config import DiveConfig


@register_pattern("sine_dive")
class SineDivePattern(DivePattern):
    """
    SINE_DIVE: 정현파 요잉/피칭 오버레이
    
    - 진폭: ±10-30° (기본 ±20°)
    - 주파수: 0.2-1.0 Hz (기본 0.5 Hz)
    - 하강률: 5-15m/s (기본 10m/s)
    - 요/피치에 sin(2π*f*t) 오버레이로 도플러/레이더 기만
    """
    
    def __init__(self, config: DiveConfig = None):
        super().__init__(config)
        self.name = "SINE_DIVE"
    
    def generate(self, base_traj: DiveTrajectory, params: PatternParams) -> DiveTrajectory:
        p = self.config.patterns
        amplitude = np.deg2rad(params.params.get('amplitude_deg', p.sine_amplitude_deg))
        frequency = params.params.get('frequency_hz', p.sine_frequency_hz)
        descent_rate = params.params.get('descent_rate_mps', p.sine_descent_rate_mps)
        
        n = len(base_traj.points)
        if n < 2:
            return base_traj
        
        t_start = base_traj.points[0].timestamp
        
        sine_points = []
        
        for bp in base_traj.points:
            t = bp.timestamp - t_start
            
            # 정현파 변위
            sine_val = np.sin(2 * np.pi * frequency * t)
            
            # 요잉 오버레이 (좌우 흔들기)
            yaw_offset = amplitude * sine_val
            
            # 피칭 오버레이 (위아래 흔들기) - 90도 위상 차
            pitch_offset = amplitude * np.sin(2 * np.pi * frequency * t + np.pi/2)
            
            # 추가 하강
            extra_descent = descent_rate * t
            
            # 위치 보정 (피칭에 의한 수평/수직 성분 변화)
            # 단순화: 수직 하강만 추가
            new_pos = bp.position + np.array([0, 0, -extra_descent])
            
            # 속도: 요/피치 각속도 추가
            omega = 2 * np.pi * frequency
            yaw_rate = amplitude * omega * np.cos(omega * t)
            pitch_rate = amplitude * omega * np.cos(omega * t + np.pi/2)
            
            # 속도 벡터 회전 (요잉)
            cos_yaw = np.cos(yaw_offset)
            sin_yaw = np.sin(yaw_offset)
            vx_new = bp.velocity[0] * cos_yaw - bp.velocity[1] * sin_yaw
            vy_new = bp.velocity[0] * sin_yaw + bp.velocity[1] * cos_yaw
            vz_new = bp.velocity[2] - descent_rate
            
            new_vel = np.array([vx_new, vy_new, vz_new])
            
            # 가속도: 각가속도 성분
            yaw_acc = -amplitude * omega**2 * np.sin(omega * t)
            pitch_acc = -amplitude * omega**2 * np.sin(omega * t + np.pi/2)
            new_acc = bp.acceleration  # 단순화
            
            new_yaw = bp.yaw + yaw_offset
            
            sine_points.append(TrajectoryPoint(
                position=new_pos,
                velocity=new_vel,
                acceleration=new_acc,
                yaw=new_yaw,
                timestamp=bp.timestamp
            ))
        
        return DiveTrajectory(
            points=sine_points,
            method=base_traj.method,
            constraints_satisfied=base_traj.constraints_satisfied,
            pullup_index=base_traj.pullup_index,
            generation_time_ms=base_traj.generation_time_ms + 1.0
        )