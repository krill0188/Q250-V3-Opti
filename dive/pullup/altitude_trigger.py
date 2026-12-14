"""고도 기반 풀업 트리거"""

from typing import Tuple
from dataclasses import dataclass

import numpy as np

from .base import PullupTrigger, TriggerResult
from ..trajectory.models import VehicleState
from ..trajectory.config import DiveConfig, get_dive_config


class AltitudeTrigger(PullupTrigger):
    """
    고도 기반 풀업 트리거
    
    조건: 현재 고도 <= 목표 풀업 고도
    최우선 순위 (하드 제약)
    """
    
    def __init__(self, config: DiveConfig = None):
        super().__init__(config or get_dive_config())
        self.name = "ALTITUDE"
        self.priority = 100  # 최우선
    
    def check(self, state: VehicleState) -> TriggerResult:
        # 목표 풀업 고도는 다이브 컨트롤러에서 설정받음
        # 여기서는 설정의 최소 풀업 고도 사용
        min_pullup = self.config.min_pullup_alt_m
        
        triggered = state.altitude <= min_pullup
        
        return TriggerResult(
            triggered=triggered,
            reason=f"Altitude {state.altitude:.1f}m <= min pullup {min_pullup}m",
            priority=self.priority
        )