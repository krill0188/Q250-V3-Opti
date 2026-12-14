"""MULTI_PULSE 패턴 - 멀티센서 기만용 패턴 순차 조합"""

import numpy as np
from numpy.typing import NDArray
from typing import Dict, Any, List

from . import DivePattern, register_pattern, PatternParams, get_pattern
from ..trajectory.models import DiveTrajectory, TrajectoryPoint
from ..trajectory.config import DiveConfig


@register_pattern("multi_pulse")
class MultiPulsePattern(DivePattern):
    """
    MULTI_PULSE: 다중 펄스 패턴 순차 실행
    
    - 펄스 수: 3-5 (기본 4)
    - 펄스 간격: 1-3초 (기본 2초)
    - 패턴 시퀀스: [SPIRAL, SINE, JINK] (기본)
    - 각 펄스마다 다른 패턴으로 멀티센서 기만
    """
    
    def __init__(self, config: DiveConfig = None):
        super().__init__(config)
        self.name = "MULTI_PULSE"
    
    def generate(self, base_traj: DiveTrajectory, params: PatternParams) -> DiveTrajectory:
        p = self.config.patterns
        pulse_count = params.params.get('pulse_count', p.multi_pulse_count)
        pulse_interval = params.params.get('pulse_interval_s', p.multi_pulse_interval_s)
        pattern_sequence = params.params.get('pattern_sequence', p.multi_pulse_sequence)
        
        n = len(base_traj.points)
        if n < 2:
            return base_traj
        
        t_start = base_traj.points[0].timestamp
        t_end = base_traj.points[-1].timestamp
        t_total = t_end - t_start
        
        # 펄스별 시간 구간 분할
        pulse_duration = t_total / pulse_count
        
        multi_points = []
        
        for bp in base_traj.points:
            t = bp.timestamp - t_start
            
            # 현재 펄스 인덱스
            pulse_idx = min(int(t / pulse_duration), pulse_count - 1)
            
            # 해당 펄스의 패턴 결정 (시퀀스 순환)
            pattern_name = pattern_sequence[pulse_idx % len(pattern_sequence)]
            pattern_instance = get_pattern(pattern_name, self.config)
            
            if pattern_instance is None:
                # 패턴 없으면 기본 궤적 유지
                multi_points.append(bp)
                continue
            
            # 펄스 내부 시간
            pulse_t = t - pulse_idx * pulse_duration
            
            # 단일 포인트에 패턴 적용하려면 베이스 궤적의 해당 구간 추출 필요
            # 여기서는 간단히 패턴별 오버레이 계산
            
            # 펄스별 파라미터 (약간씩 변형)
            pulse_params = PatternParams(params={
                **params.params,
                'pulse_index': pulse_idx,
                'pulse_progress': pulse_t / pulse_duration
            })
            
            # 패턴별 오버레이 계산 (간소화: 위치/속도 오프셋만)
            offset_pos, offset_vel, offset_yaw = self._compute_pattern_offset(
                pattern_instance, pattern_name, pulse_t, pulse_duration, pulse_params
            )
            
            new_pos = bp.position + offset_pos
            new_vel = bp.velocity + offset_vel
            new_acc = bp.acceleration  # 단순화
            new_yaw = bp.yaw + offset_yaw
            
            multi_points.append(TrajectoryPoint(
                position=new_pos,
                velocity=new_vel,
                acceleration=new_acc,
                yaw=new_yaw,
                timestamp=bp.timestamp
            ))
        
        return DiveTrajectory(
            points=multi_points,
            method=base_traj.method,
            constraints_satisfied=base_traj.constraints_satisfied,
            pullup_index=base_traj.pullup_index,
            generation_time_ms=base_traj.generation_time_ms + 3.0
        )
    
    def _compute_pattern_offset(self, pattern: DivePattern, pattern_name: str,
                               t: float, pulse_duration: float, 
                               params: PatternParams) -> tuple:
        """패턴별 오프셋 계산 (단일 포인트용)"""
        progress = t / pulse_duration
        smooth = 3 * progress**2 - 2 * progress**3
        
        p = self.config.patterns
        
        if pattern_name == "spiral_dive":
            radius = p.spiral_radius_m
            turn_rate = np.deg2rad(p.spiral_turn_rate_dps)
            descent = p.spiral_descent_rate_mps
            
            theta = turn_rate * t
            dx = radius * np.cos(theta) * smooth
            dy = radius * np.sin(theta) * smooth
            dz = -descent * t * smooth
            
            vx = -radius * turn_rate * np.sin(theta) * smooth
            vy = radius * turn_rate * np.cos(theta) * smooth
            vz = -descent * smooth
            dyaw = theta * smooth
            
        elif pattern_name == "sine_dive":
            amp = np.deg2rad(p.sine_amplitude_deg)
            freq = p.sine_frequency_hz
            descent = p.sine_descent_rate_mps
            
            sine_val = np.sin(2 * np.pi * freq * t)
            dx = dy = 0
            dz = -descent * t * smooth
            
            vx = vy = 0
            vz = -descent * smooth
            dyaw = amp * sine_val * smooth
            
        elif pattern_name == "random_jink":
            max_angle = np.deg2rad(p.jink_max_angle_change_deg)
            descent = p.jink_descent_rate_mps
            
            # 간소화: 작은 랜덤 오프셋
            dx = dy = 0
            dz = -descent * t * smooth
            dyaw = max_angle * 0.3 * smooth
            
            vx = vy = 0
            vz = -descent * smooth
            
        else:
            dx = dy = dz = 0
            vx = vy = vz = 0
            dyaw = 0
        
        return (np.array([dx, dy, dz]), np.array([vx, vy, vz]), dyaw)