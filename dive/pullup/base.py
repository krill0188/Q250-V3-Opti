"""풀업 트리거 베이스 클래스"""

from abc import ABC, abstractmethod
from typing import Tuple, Optional
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from ..trajectory.models import VehicleState
from ..trajectory.config import DiveConfig, get_dive_config


@dataclass
class TriggerResult:
    """트리거 결과"""
    triggered: bool
    reason: str
    priority: int = 0  # 높을수록 우선


class PullupTrigger(ABC):
    """풀업 트리거 추상 베이스 클래스"""
    
    def __init__(self, config: Optional[DiveConfig] = None):
        self.config = config or get_dive_config()
        self.name = self.__class__.__name__.replace('Trigger', '').upper()
        self.enabled = True
        self.priority = 0
    
    @abstractmethod
    def check(self, state: VehicleState) -> TriggerResult:
        """풀업 트리거 조건 확인"""
        pass
    
    def is_enabled(self) -> bool:
        return self.enabled
    
    def set_enabled(self, enabled: bool):
        self.enabled = enabled