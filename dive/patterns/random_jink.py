"""RANDOM_JINK 패턴 - 추적 알고리즘 기만용 랜덤 스텝 기동"""

import numpy as np
from numpy.typing import NDArray
from typing import Dict, Any

from . import DivePattern, register_pattern, PatternParams
from ..trajectory.models import DiveTrajectory, TrajectoryPoint
from ..trajectory.config import DiveConfig


@register_pattern("random_jink")
class RandomJinkPattern(DivePattern):
    """
    RANDOM_JINK: 랜덤 스텝 요잉/피칭/롤
    
    - 최대 각도 변화: ±15-45° (기본 ±30°)
    - 최소 구간: 0.5-2.0초 (기본 1.0초)
    - 하강률: 5-15m/s (기본 10m/s)
    - 랜덤한 각도 변화로 추적 필터 혼란 유도
    - 시드 고정으로 재현성 보장
    """
    
    def __init__(self, config: DiveConfig = None, seed: int = 42):
        super().__init__(config)
        self.name = "RANDOM_JINK"
        self.seed = seed
        self._rng = np.random.default_rng(seed)
    
    def generate(self, base_traj: DiveTrajectory, params: PatternParams) -> DiveTrajectory:
        p = self.config.patterns
        max_angle = np.deg2rad(params.params.get('max_angle_change_deg', p.jink_max_angle_change_deg))
        min_segment = params.params.get('min_segment_s', p.jink_min_segment_s)
        descent_rate = params.params.get('descent_rate_mps', p.jink_descent_rate_mps)
        
        n = len(base_traj.points)
        if n < 2:
            return base_traj
        
        t_start = base_traj.points[0].timestamp
        t_end = base_traj.points[-1].timestamp
        t_total = t_end - t_start
        
        # 세그먼트 생성 (랜덤 길이)
        segments = []
        t_current = 0.0
        while t_current < t_total:
            seg_duration = self._rng.uniform(min_segment, min_segment * 2)
            if t_current + seg_duration > t_total:
                seg_duration = t_total - t_current
            
            # 랜덤 목표 각도 (롤/피치/요 각각 독립)
            target_roll = self._rng.uniform(-max_angle, max_angle)
            target_pitch = self._rng.uniform(-max_angle, max_angle)
            target_yaw = self._rng.uniform(-max_angle, max_angle)
            
            segments.append({
                'start': t_current,
                'end': t_current + seg_duration,
                'roll': target_roll,
                'pitch': target_pitch,
                'yaw': target_yaw
            })
            t_current += seg_duration
        
        jink_points = []
        
        for bp in base_traj.points:
            t = bp.timestamp - t_start
            
            # 현재 세그먼트 찾기
            seg = None
            for s in segments:
                if s['start'] <= t < s['end']:
                    seg = s
                    break
            
            if seg is None:
                # 마지막 세그먼트 이후
                seg = segments[-1] if segments else {'roll': 0, 'pitch': 0, 'yaw': 0}
            
            # 세그먼트 내 보간 (부드러운 전이)
            seg_progress = (t - seg['start']) / (seg['end'] - seg['start']) if seg['end'] > seg['start'] else 1.0
            seg_progress = np.clip(seg_progress, 0, 1)
            
            # S-커브 보간
            smooth = 3 * seg_progress**2 - 2 * seg_progress**3
            
            roll_offset = seg['roll'] * smooth
            pitch_offset = seg['pitch'] * smooth
            yaw_offset = seg['yaw'] * smooth
            
            # 추가 하강
            extra_descent = descent_rate * t
            new_pos = bp.position + np.array([0, 0, -extra_descent])
            
            # 속도 회전
            cr, sr = np.cos(roll_offset), np.sin(roll_offset)
            cp, sp = np.cos(pitch_offset), np.sin(pitch_offset)
            cy, sy = np.cos(yaw_offset), np.sin(yaw_offset)
            
            # 회전 행렬 (ZYX 순서: yaw -> pitch -> roll)
            R = np.array([
                [cy*cp, cy*sp*sr - sy*cr, cy*sp*cr + sy*sr],
                [sy*cp, sy*sp*sr + cy*cr, sy*sp*cr - cy*sr],
                [-sp,   cp*sr,            cp*cr]
            ])
            new_vel = R @ bp.velocity
            new_vel[2] -= descent_rate  # 추가 하강
            
            # 가속도 회전
            new_acc = R @ bp.acceleration
            
            new_yaw = bp.yaw + yaw_offset
            
            jink_points.append(TrajectoryPoint(
                position=new_pos,
                velocity=new_vel,
                acceleration=new_acc,
                yaw=new_yaw,
                timestamp=bp.timestamp
            ))
        
        return DiveTrajectory(
            points=jink_points,
            method=base_traj.method,
            constraints_satisfied=base_traj.constraints_satisfied,
            pullup_index=base_traj.pullup_index,
            generation_time_ms=base_traj.generation_time_ms + 2.0
        )