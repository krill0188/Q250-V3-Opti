"""기만 패턴 베이스 클래스 및 레지스트리"""

from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from ..trajectory.models import DiveTrajectory, TrajectoryPoint
from ..trajectory.config import get_dive_config, DiveConfig


@dataclass
class PatternParams:
    """패턴 파라미터 컨테이너"""
    params: Dict[str, Any] = None
    
    def __post_init__(self):
        if self.params is None:
            self.params = {}


class DivePattern(ABC):
    """기만 패턴 추상 베이스 클래스"""
    
    def __init__(self, config: Optional[DiveConfig] = None):
        self.config = config or get_dive_config()
        self.name: str = self.__class__.__name__.replace('Pattern', '').upper()
    
    @abstractmethod
    def generate(self, base_traj: DiveTrajectory, params: PatternParams) -> DiveTrajectory:
        """
        기본 궤적에 패턴 오버레이 적용
        
        Args:
            base_traj: 기본 다이브 궤적
            params: 패턴별 파라미터
        
        Returns:
            패턴이 적용된 새 궤적
        """
        pass
    
    def _blend_trajectories(self, base: DiveTrajectory, overlay: DiveTrajectory,
                           weight: float = 0.3) -> DiveTrajectory:
        """
        두 궤적 블렌딩 (가중 평균)
        
        Args:
            base: 기본 궤적
            overlay: 오버레이 궤적
            weight: 오버레이 가중치 (0~1)
        
        Returns:
            블렌딩된 궤적
        """
        if len(base.points) != len(overlay.points):
            # 시간 기준 리샘플링 필요
            overlay = self._resample_trajectory(overlay, base)
        
        blended_points = []
        for bp, op in zip(base.points, overlay.points):
            blended_points.append(TrajectoryPoint(
                position=(1 - weight) * bp.position + weight * op.position,
                velocity=(1 - weight) * bp.velocity + weight * op.velocity,
                acceleration=(1 - weight) * bp.acceleration + weight * op.acceleration,
                yaw=bp.yaw + weight * self._angle_diff(bp.yaw, op.yaw),
                timestamp=bp.timestamp
            ))
        
        return DiveTrajectory(
            points=blended_points,
            method=base.method,
            constraints_satisfied=base.constraints_satisfied and overlay.constraints_satisfied,
            pullup_index=base.pullup_index,
            generation_time_ms=base.generation_time_ms + overlay.generation_time_ms
        )
    
    def _resample_trajectory(self, traj: DiveTrajectory, 
                            target: DiveTrajectory) -> DiveTrajectory:
        """타겟 궤적 타임스탬프에 맞춰 리샘플링"""
        resampled = []
        for tp in target.points:
            interp = traj.get_point_at_time(tp.timestamp)
            if interp:
                resampled.append(interp)
            else:
                resampled.append(tp)
        return DiveTrajectory(
            points=resampled,
            method=traj.method,
            constraints_satisfied=traj.constraints_satisfied,
            pullup_index=traj.pullup_index,
            generation_time_ms=traj.generation_time_ms
        )
    
    def _angle_diff(self, a1: float, a2: float) -> float:
        """각도 차이 (-π ~ π)"""
        diff = a2 - a1
        while diff > np.pi:
            diff -= 2 * np.pi
        while diff < -np.pi:
            diff += 2 * np.pi
        return diff


# 패턴 레지스트리
PATTERN_REGISTRY: Dict[str, type] = {}


def register_pattern(name: str):
    """패턴 클래스 등록 데코레이터"""
    def decorator(cls):
        PATTERN_REGISTRY[name.lower()] = cls
        return cls
    return decorator


def get_pattern(name: str, config: Optional[DiveConfig] = None) -> Optional[DivePattern]:
    """이름으로 패턴 인스턴스 생성"""
    cls = PATTERN_REGISTRY.get(name.lower())
    if cls:
        return cls(config)
    return None


def list_patterns() -> list:
    """등록된 패턴 목록"""
    return list(PATTERN_REGISTRY.keys())

# 패턴 모듈 import (데코레이터 실행 위해)
from . import spiral_dive, sine_dive, random_jink, fake_crash, multi_pulse