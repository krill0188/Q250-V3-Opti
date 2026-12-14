"""FAKE_CRASH 패턴 - 광학/IR 센서 기만용 급강하 시뮬레이션"""

import numpy as np
from numpy.typing import NDArray
from typing import Dict, Any

from . import DivePattern, register_pattern, PatternParams
from ..trajectory.models import DiveTrajectory, TrajectoryPoint
from ..trajectory.config import DiveConfig, get_dive_config


@register_pattern("fake_crash")
class FakeCrashPattern(DivePattern):
    """
    FAKE_CRASH: 급강하 → 급풀업 시뮬레이션 (추락 위장)
    
    - 급강하각: 70-85° (기본 80°)
    - 지속시간: 2-5초 (기본 3초)
    - 풀업고도: 30-50m (기본 40m)
    - 광학/IR 센서에 추락으로 보이게 함
    """
    
    def __init__(self, config: DiveConfig = None):
        super().__init__(config or get_dive_config())
        self.name = "FAKE_CRASH"
    
    def generate(self, base_traj: DiveTrajectory, params: PatternParams) -> DiveTrajectory:
        p = self.config.patterns
        crash_angle = np.deg2rad(params.params.get('dive_angle_deg', p.fake_crash_dive_angle_deg))
        duration = params.params.get('duration_s', p.fake_crash_duration_s)
        pullup_alt = params.params.get('pullup_alt_m', p.fake_crash_pullup_alt_m)
        
        n = len(base_traj.points)
        if n < 2:
            return base_traj
        
        t_start = base_traj.points[0].timestamp
        t_mid = t_start + duration  # 급강하 종료 시점
        
        crash_points = []
        
        for bp in base_traj.points:
            t = bp.timestamp - t_start
            
            # 속도 크기 계산
            bp_speed = float(np.linalg.norm(bp.velocity))
            
            if t <= duration:
                # === 급강하 단계 ===
                # 각도: 현재 → crash_angle (부드럽게)
                progress = t / duration
                smooth = 3 * progress**2 - 2 * progress**3  # S-커브
                current_angle = smooth * crash_angle
                
                # 속도: 급가속
                speed_factor = 1.0 + 0.5 * progress  # 1.0 → 1.5배
                
                # 위치: 급강하 궤적
                vz = -speed_factor * bp_speed * np.sin(current_angle)
                v_horiz = speed_factor * bp_speed * np.cos(current_angle)
                
                new_pos = bp.position + np.array([
                    v_horiz * np.cos(bp.yaw) * 0.1,
                    v_horiz * np.sin(bp.yaw) * 0.1,
                    vz * 0.1
                ])
                
                new_vel = np.array([
                    v_horiz * np.cos(bp.yaw),
                    v_horiz * np.sin(bp.yaw),
                    vz
                ])
                
                new_acc = np.array([0, 0, 9.80665])
                new_yaw = bp.yaw
                
            else:
                # === 급풀업 단계 ===
                t_pullup = t - duration
                pullup_duration = 2.0  # 2초 내 풀업
                
                if t_pullup < pullup_duration:
                    progress = t_pullup / pullup_duration
                    smooth = 3 * progress**2 - 2 * progress**3
                    
                    # 피치: crash_angle → 0
                    current_angle = crash_angle * (1 - smooth)
                    
                    vz = -bp_speed * np.sin(current_angle)
                    v_horiz = bp_speed * np.cos(current_angle)
                    
                    new_pos = bp.position + np.array([
                        v_horiz * np.cos(bp.yaw) * 0.1,
                        v_horiz * np.sin(bp.yaw) * 0.1,
                        vz * 0.1
                    ])
                    
                    new_vel = np.array([
                        v_horiz * np.cos(bp.yaw),
                        v_horiz * np.sin(bp.yaw),
                        vz
                    ])
                    
                    new_acc = np.array([0, 0, 9.80665])
                    new_yaw = bp.yaw
                else:
                    # 풀업 완료 → 기본 궤적 합류
                    new_pos = bp.position
                    new_vel = bp.velocity
                    new_acc = bp.acceleration
                    new_yaw = bp.yaw
            
            crash_points.append(TrajectoryPoint(
                position=new_pos,
                velocity=new_vel,
                acceleration=new_acc,
                yaw=new_yaw,
                timestamp=bp.timestamp
            ))
        
        # 풀업 인덱스 조정 (급강하 종료 시점)
        pullup_index = int(duration / (base_traj.points[1].timestamp - base_traj.points[0].timestamp))
        pullup_index = min(pullup_index, len(crash_points) - 1)
        
        return DiveTrajectory(
            points=crash_points,
            method=base_traj.method,
            constraints_satisfied=base_traj.constraints_satisfied,
            pullup_index=pullup_index,
            generation_time_ms=base_traj.generation_time_ms + 2.0
        )