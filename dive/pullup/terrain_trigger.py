"""지형 기반 풀업 트리거 (DEM 연동 - Phase 4에서는 스텁)"""

import numpy as np

from .base import PullupTrigger, TriggerResult
from ..trajectory.models import VehicleState
from ..trajectory.config import DiveConfig, get_dive_config


class TerrainTrigger(PullupTrigger):
    """
    지형 기반 풀업 트리거 (DEM 연동)
    
    조건: 지형고도 + 여유고도 >= 현재고도
    Phase 4에서는 스텁 구현 (항상 False 반환)
    Phase 5/6에서 DEM 로더 연동 시 구현
    """
    
    def __init__(self, config: DiveConfig = None):
        super().__init__(config or get_dive_config())
        self.name = "TERRAIN"
        self.priority = 70  # 라이다 다음 우선순위
        
        self.clearance = self.config.triggers.terrain_clearance_m
        self._dem_loader = None  # Phase 5에서 주입
    
    def set_dem_loader(self, dem_loader):
        """DEM 로더 설정 (Phase 5에서 사용)"""
        self._dem_loader = dem_loader
    
    def check(self, state: VehicleState) -> TriggerResult:
        # Phase 4: 스텁 - 항상 False 반환
        if self._dem_loader is None:
            return TriggerResult(
                triggered=False,
                reason="DEM loader not available (Phase 4 stub)",
                priority=self.priority
            )
        
        # Phase 5+: DEM에서 지형고도 조회
        try:
            terrain_alt = self._dem_loader.get_elevation(
                state.position[0], state.position[1]  # North, East
            )
            
            required_alt = terrain_alt + self.clearance
            triggered = state.altitude <= required_alt
            
            return TriggerResult(
                triggered=triggered,
                reason=f"Terrain alt {terrain_alt:.1f}m + clearance {self.clearance}m "
                       f">= current {state.altitude:.1f}m",
                priority=self.priority
            )
        except Exception as e:
            return TriggerResult(
                triggered=False,
                reason=f"DEM query failed: {e}",
                priority=self.priority
            )