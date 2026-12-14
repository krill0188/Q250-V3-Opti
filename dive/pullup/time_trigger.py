"""시간 기반 풀업 트리거 (최대 다이브 시간 초과)"""

import numpy as np

from .base import PullupTrigger, TriggerResult
from ..trajectory.models import VehicleState
from ..trajectory.config import DiveConfig, get_dive_config


class TimeTrigger(PullupTrigger):
    """
    시간 기반 풀업 트리거
    
    조건: 다이브 지속시간 >= 최대 허용 시간
    안전 한계용
    """
    
    def __init__(self, config: DiveConfig = None):
        super().__init__(config or get_dive_config())
        self.name = "TIME"
        self.priority = 60  # 중간 우선순위
        
        self.max_dive_time = self.config.max_dive_duration_s
        self._dive_start_time: float = 0.0
    
    def set_dive_start_time(self, timestamp: float):
        """다이브 시작 시간 설정"""
        self._dive_start_time = timestamp
    
    def check(self, state: VehicleState) -> TriggerResult:
        if self._dive_start_time <= 0:
            return TriggerResult(
                triggered=False,
                reason="Dive not started",
                priority=self.priority
            )
        
        elapsed = state.timestamp - self._dive_start_time
        triggered = elapsed >= self.max_dive_time
        
        return TriggerResult(
            triggered=triggered,
            reason=f"Dive time {elapsed:.1f}s >= max {self.max_dive_time}s",
            priority=self.priority
        )