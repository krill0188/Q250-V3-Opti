"""라이다 기반 풀업 트리거 (전방 장애물/지형 회피)"""

from typing import Tuple
from dataclasses import dataclass

import numpy as np

from .base import PullupTrigger, TriggerResult
from ..trajectory.models import VehicleState
from ..trajectory.config import DiveConfig, get_dive_config


class LidarTrigger(PullupTrigger):
    """
    라이다 기반 풀업 트리거
    
    조건: 전방 라이다 거리 <= 임계값 AND 수직 속도 < 임계값 (하강 중)
    지형 회피용
    """
    
    def __init__(self, config: DiveConfig = None):
        super().__init__(config or get_dive_config())
        self.name = "LIDAR"
        self.priority = 80  # 고우선순위
        
        # 임계값 (설정에서 가져옴)
        self.distance_threshold = self.config.triggers.lidar_distance_m
        self.vertical_speed_threshold = self.config.triggers.lidar_vertical_speed_mps
    
    def check(self, state: VehicleState) -> TriggerResult:
        # 라이다 데이터 없으면 트리거 안 함
        if state.lidar_forward is None:
            return TriggerResult(
                triggered=False,
                reason="No lidar data",
                priority=self.priority
            )
        
        distance_ok = state.lidar_forward <= self.distance_threshold
        descending_fast = state.vertical_speed <= self.vertical_speed_threshold
        
        triggered = distance_ok and descending_fast
        
        return TriggerResult(
            triggered=triggered,
            reason=f"Lidar {state.lidar_forward:.1f}m <= {self.distance_threshold}m "
                   f"AND v_down {state.vertical_speed:.1f} <= {self.vertical_speed_threshold}",
            priority=self.priority
        )