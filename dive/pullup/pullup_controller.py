"""풀업 컨트롤러 - 트리거 통합 및 풀업 궤적 생성"""

from typing import List, Optional, Tuple

import numpy as np
from numpy.typing import NDArray

from ..trajectory.models import VehicleState, DiveTrajectory, TrajectoryPoint, DiveCommand
from ..trajectory.config import DiveConfig, get_dive_config
from . import PullupTrigger, TriggerResult
from .altitude_trigger import AltitudeTrigger
from .lidar_trigger import LidarTrigger
from .time_trigger import TimeTrigger
from .terrain_trigger import TerrainTrigger
from ..trajectory.geometric_fallback import GeometricFallback


class PullupController:
    """
    풀업 통합 컨트롤러
    
    - 다중 트리거 관리 (우선순위 기반)
    - 풀업 궤적 생성 (기하학적 폴백 사용)
    - 풀업 실행 모니터링
    """
    
    def __init__(self, config: DiveConfig = None):
        self.config = config or get_dive_config()
        self.g = 9.80665
        self.max_pitch_rate = np.deg2rad(self.config.max_pullup_pitch_rate_dps)
        
        # 트리거 초기화 (우선순위 순 정렬)
        self.triggers: List[PullupTrigger] = [
            AltitudeTrigger(self.config),      # priority 100
            LidarTrigger(self.config),         # priority 80
            TerrainTrigger(self.config),       # priority 70
            TimeTrigger(self.config),          # priority 60
        ]
        
        # 기하학적 폴백으로 풀업 궤적 생성
        self.geo_fallback = GeometricFallback(self.config)
        
        # 상태
        self._dive_start_time: float = 0.0
        self._pullup_triggered: bool = False
        self._pullup_reason: str = ""
        self._current_pullup_traj: Optional[DiveTrajectory] = None
    
    def check_triggers(self, state: VehicleState) -> Tuple[bool, str]:
        """
        모든 트리거 확인 (우선순위 높은 순)
        
        Returns:
            (triggered, reason)
        """
        if self._pullup_triggered:
            return True, self._pullup_reason
        
        # 시간 트리거에 다이브 시작 시간 설정
        for trigger in self.triggers:
            if isinstance(trigger, TimeTrigger):
                trigger.set_dive_start_time(self._dive_start_time)
        
        # 우선순위 내림차순으로 정렬하여 확인
        sorted_triggers = sorted(self.triggers, key=lambda t: -t.priority)
        
        for trigger in sorted_triggers:
            if not trigger.is_enabled():
                continue
            
            result = trigger.check(state)
            if result.triggered:
                self._pullup_triggered = True
                self._pullup_reason = f"{trigger.name}: {result.reason}"
                return True, self._pullup_reason
        
        return False, ""
    
    def set_dive_start_time(self, timestamp: float):
        """다이브 시작 시간 설정 (시간 트리거용)"""
        self._dive_start_time = timestamp
        for trigger in self.triggers:
            if isinstance(trigger, TimeTrigger):
                trigger.set_dive_start_time(timestamp)
    
    def reset(self):
        """풀업 상태 리셋"""
        self._pullup_triggered = False
        self._pullup_reason = ""
        self._current_pullup_traj = None
        for trigger in self.triggers:
            if isinstance(trigger, TimeTrigger):
                trigger.set_dive_start_time(0.0)
    
    def is_pullup_triggered(self) -> bool:
        return self._pullup_triggered
    
    def get_pullup_reason(self) -> str:
        return self._pullup_reason
    
    def generate_pullup_trajectory(self, state: VehicleState, 
                                   cmd: Optional[DiveCommand] = None) -> DiveTrajectory:
        """
        현재 상태에서 풀업 궤적 생성
        
        기하학적 폴백 사용 (해석적, <2ms)
        """
        # 현재 다이브 각도 추정 (속도 벡터에서)
        v_horiz = np.linalg.norm(state.velocity[:2])
        v_down = state.velocity[2]
        current_dive_angle = np.arctan2(v_down, v_horiz) if v_horiz > 0 else 0
        
        # 풀업용 가상 명령 생성
        pullup_cmd = DiveCommand(
            action="START",
            target_alt=state.altitude,
            dive_angle_deg=np.rad2deg(max(current_dive_angle, 0)),
            dive_speed_mps=state.speed,
            pullup_alt=cmd.pullup_alt,
            pattern=None  # 풀업 중 기만 패턴 비활성화
        )
        
        # 기하학적 폴백으로 풀업 궤적 생성
        traj = self.geo_fallback.generate(pullup_cmd)
        
        # 현재 상태에 맞게 시간/위치 오프셋 적용
        traj = self._offset_trajectory(traj, state)
        
        self._current_pullup_traj = traj
        return traj
    
    def _offset_trajectory(self, traj: DiveTrajectory, 
                          state: VehicleState) -> DiveTrajectory:
        """궤적을 현재 상태에 맞게 오프셋"""
        if not traj.points:
            return traj
        
        # 첫 포인트를 현재 위치/속도로 정렬
        first = traj.points[0]
        pos_offset = state.position - first.position
        vel_offset = state.velocity - first.velocity
        
        offset_points = []
        for p in traj.points:
            offset_points.append(TrajectoryPoint(
                position=p.position + pos_offset,
                velocity=p.velocity + vel_offset,
                acceleration=p.acceleration,
                yaw=p.yaw,
                timestamp=p.timestamp + state.timestamp
            ))
        
        return DiveTrajectory(
            points=offset_points,
            method=traj.method,
            constraints_satisfied=traj.constraints_satisfied,
            pullup_index=traj.pullup_index,
            generation_time_ms=traj.generation_time_ms
        )
    
    def get_pullup_progress(self, state: VehicleState) -> float:
        """풀업 진행도 (0~1)"""
        if self._current_pullup_traj is None:
            return 0.0
        
        # 수직 속도가 양수가 되면 풀업 완료
        if state.vertical_speed >= 0:
            return 1.0
        
        # 고도 기반 진행도
        pullup_alt = self.config.min_pullup_alt_m
        if state.altitude <= pullup_alt:
            return 1.0
        
        return 0.5  # 풀업 중
    
    def is_pullup_complete(self, state: VehicleState) -> bool:
        """풀업 완료 확인"""
        return (state.vertical_speed >= 0 and 
                state.altitude >= self.config.min_pullup_alt_m)
    
    def get_trigger_status(self) -> dict:
        """모든 트리거 상태 반환 (디버깅용)"""
        return {
            trigger.name: {
                'enabled': trigger.is_enabled(),
                'priority': trigger.priority
            }
            for trigger in self.triggers
        }


# 전역 컨트롤러 인스턴스
_pullup_controller: Optional['PullupController'] = None


def get_pullup_controller(config: DiveConfig = None) -> 'PullupController':
    """전역 풀업 컨트롤러 인스턴스 반환"""
    global _pullup_controller
    if _pullup_controller is None:
        _pullup_controller = PullupController(config)
    return _pullup_controller


def reset_pullup_controller():
    """컨트롤러 리셋 (테스트용)"""
    global _pullup_controller
    _pullup_controller = None