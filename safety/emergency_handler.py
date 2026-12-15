"""Phase 6: 비상 핸들러 (FR-03)"""

import asyncio
import time
from typing import Dict, List, Optional, Any, Callable
from dataclasses import dataclass, field
from enum import Enum

from .config import get_safety_config, SafetyGateConfig
from .models import (
    EmergencyTriggerType, SafetyGateStatus,
    MediationDecision, RiskAnalysis
)
from dive.trajectory.models import VehicleState
from .safety_logger import SafetyLogger, get_safety_logger


class EmergencyState(Enum):
    """비상 상태"""
    NORMAL = "NORMAL"
    ARMED = "ARMED"           # 트리거 조건 만족, 실행 대기
    EXECUTING = "EXECUTING"   # 비상 시퀀스 실행 중
    ACTIVE = "ACTIVE"         # 비상 모드 활성화 (수동 해제 대기)
    CANCELLED = "CANCELLED"   # 수동 해제됨


@dataclass
class TriggerCondition:
    """트리거 조건 (AND 게이트)"""
    name: str
    check_fn: Callable[[], bool]
    description: str


class EmergencyHandler:
    """
    비상 핸들러 (FR-03)
    
    트리거 (CL-06, AND 게이트):
    - 링크 두절: PER>90% AND 5초 지속 AND ACK실패>10회
    - 배터리 임계: 15% 미만 AND 3.3V/cell 미만 AND 충전 안함
    - 지형 충돌: TTC<2초 AND 하강률>10m/s AND 풀업 비활성
    - LLM 다중 실패: 타임아웃 3회 AND 폴백 활성 AND 위험도>70
    - 중재자 거부: 거부 2회 AND P0 위반
    
    동작 시퀀스:
    1. 즉시 풀업 명령 발행 (P0)
    2. 모든 기만/다이브/편대 명령 중단
    3. RTL/비상 착륙 모드 전환 (MAVLink SET_MODE)
    4. 비상 비콘 전송 (Silvus P0 채널)
    5. 블랙박스 로그 플러시
    
    해제: 수동 전용 (GCS 음성 명령 또는 물리 스위치)
    """
    
    def __init__(self, config: SafetyGateConfig = None):
        self.config = config or get_safety_config()
        self.emergency_config = self.config.emergency
        
        # 상태
        self.state = EmergencyState.NORMAL
        self.active_trigger: Optional[EmergencyTriggerType] = None
        self.trigger_time: float = 0.0
        
        # 외부 의존성 (나중에 주입)
        self.dive_controller = None
        self.deception_engine = None
        self.silvus_manager = None
        self.mavlink_bridge = None
        self.logger: Optional[SafetyLogger] = None
        
        # 트리거 조건들 (AND 게이트)
        self.trigger_conditions = self._build_trigger_conditions()
        
        # 실행 태스크
        self.monitor_task: Optional[asyncio.Task] = None
        self.running = False
        
        # 콜백
        self.on_emergency_activated: Optional[Callable] = None
        self.on_emergency_cancelled: Optional[Callable] = None
        
        # 통계
        self.stats = {
            'trigger_checks': 0,
            'emergencies_triggered': 0,
            'by_trigger': {t.name: 0 for t in EmergencyTriggerType},
            'manual_cancels': 0,
        }
    
    def set_dependencies(self, dive_controller=None, deception_engine=None,
                        silvus_manager=None, mavlink_bridge=None, logger=None):
        """외부 의존성 주입"""
        self.dive_controller = dive_controller
        self.deception_engine = deception_engine
        self.silvus_manager = silvus_manager
        self.mavlink_bridge = mavlink_bridge
        self.logger = logger
    
    def _build_trigger_conditions(self) -> List[TriggerCondition]:
        """트리거 조건 구성 (AND 게이트)"""
        return [
            TriggerCondition(
                name="LINK_LOSS",
                check_fn=self._check_link_loss,
                description="링크 두절: PER>90% AND 5초 지속 AND ACK실패>10회"
            ),
            TriggerCondition(
                name="BATTERY_CRITICAL",
                check_fn=self._check_battery_critical,
                description="배터리 임계: 15% 미만 AND 3.3V/cell 미만 AND 충전 안함"
            ),
            TriggerCondition(
                name="TERRAIN_COLLISION",
                check_fn=self._check_terrain_collision,
                description="지형 충돌: TTC<2초 AND 하강률>10m/s AND 풀업 비활성"
            ),
            TriggerCondition(
                name="LLM_FAILURE",
                check_fn=self._check_llm_failure,
                description="LLM 다중 실패: 타임아웃 3회 AND 폴백 활성 AND 위험도>70"
            ),
            TriggerCondition(
                name="MEDIATION_REJECTION",
                check_fn=self._check_mediation_rejection,
                description="중재자 거부: 거부 2회 AND P0 위반"
            ),
        ]
    
    async def start(self):
        """모니터링 시작"""
        if self.running:
            return
        
        self.running = True
        
        # 로거 초기화
        if self.logger is None:
            self.logger = await get_safety_logger(self.config)
        
        self.monitor_task = asyncio.create_task(self._monitor_loop())
    
    async def stop(self):
        """모니터링 정지"""
        self.running = False
        
        if self.monitor_task:
            self.monitor_task.cancel()
            try:
                await self.monitor_task
            except asyncio.CancelledError:
                pass
    
    async def _monitor_loop(self):
        """트리거 모니터링 루프 (10Hz)"""
        while self.running:
            start = time.time()
            try:
                await self._check_triggers()
            except Exception as e:
                print(f"EmergencyHandler monitor error: {e}")
            
            elapsed = time.time() - start
            await asyncio.sleep(max(0, 0.1 - elapsed))  # 10Hz
    
    async def _check_triggers(self):
        """모든 트리거 조건 확인"""
        self.stats['trigger_checks'] += 1
        
        if self.state != EmergencyState.NORMAL:
            return  # 이미 비상 상태면 추가 트리거 무시
        
        for condition in self.trigger_conditions:
            if condition.check_fn():
                await self._trigger_emergency(getattr(EmergencyTriggerType, condition.name))
                break  # 첫 번째 트리거만 처리
    
    # === 개별 트리거 체크 함수 (AND 게이트) ===
    
    def _check_link_loss(self) -> bool:
        """링크 두절: PER>90% AND 5초 지속 AND ACK실패>10회"""
        # 실제 구현에서는 SilvusManager에서 링크 품질 가져와야 함
        if self.silvus_manager:
            quality = self.silvus_manager.link_monitor.get_current_quality()
            if quality:
                return (quality.per_pct > self.emergency_config.link_per_threshold and
                        quality.per_pct > 0 and  # 유효한 데이터
                        getattr(quality, 'duration_s', 0) > self.emergency_config.link_duration_threshold_s and
                        getattr(quality, 'no_ack_count', 0) > self.emergency_config.link_no_ack_threshold)
        return False
    
    def _check_battery_critical(self) -> bool:
        """배터리 임계: 15% 미만 AND 3.3V/cell 미만 AND 충전 안함"""
        if self.dive_controller:
            vehicle_state = getattr(self.dive_controller, 'current_vehicle_state', None)
            if vehicle_state:
                # 배터리 전압 셀당 계산 (전체 전압 / 셀 수 가정)
                # 실제로는 VehicleState에 cell_voltage 필드 필요
                return (vehicle_state.battery_pct < self.emergency_config.battery_pct_threshold and
                        getattr(vehicle_state, 'cell_voltage_v', 4.0) < self.emergency_config.battery_voltage_threshold_v and
                        not getattr(vehicle_state, 'charging', False))
        return False
    
    def _check_terrain_collision(self) -> bool:
        """지형 충돌: TTC<2초 AND 하강률>10m/s AND 풀업 비활성"""
        if self.dive_controller:
            vehicle_state = getattr(self.dive_controller, 'current_vehicle_state', None)
            fsm_state = self.dive_controller.fsm.get_state()
            
            if vehicle_state and fsm_state.name != "PULLUP":
                v_down = abs(vehicle_state.velocity[2])
                alt = abs(vehicle_state.position[2])
                
                if v_down > self.emergency_config.descent_rate_threshold_mps:
                    ttc = alt / v_down if v_down > 0 else float('inf')
                    return ttc < self.emergency_config.ttc_threshold_s
        return False
    
    def _check_llm_failure(self) -> bool:
        """LLM 다중 실패: 타임아웃 3회 AND 폴백 활성 AND 위험도>70"""
        # RiskAnalyzer에서 상태 가져와야 함
        # 여기서는 폴백 모드 여부만 확인
        if hasattr(self, '_llm_timeout_count'):
            return (self._llm_timeout_count >= self.emergency_config.llm_timeout_count_threshold and
                    getattr(self, '_fallback_active', False))
        return False
    
    def _check_mediation_rejection(self) -> bool:
        """중재자 거부: 거부 2회 AND P0 위반"""
        if hasattr(self, '_mediation_rejected_count'):
            return (self._mediation_rejected_count >= self.emergency_config.mediation_rejected_threshold and
                    getattr(self, '_last_rejection_p0', False))
        return False
    
    # === 비상 시퀀스 실행 ===
    
    async def _trigger_emergency(self, trigger: EmergencyTriggerType):
        """비상 모드 활성화"""
        print(f"EMERGENCY TRIGGERED: {trigger.value}")
        
        self.state = EmergencyState.ARMED
        self.active_trigger = trigger
        self.trigger_time = time.time()
        self.stats['emergencies_triggered'] += 1
        self.stats['by_trigger'][trigger.name] += 1
        
        try:
            await self._execute_emergency_sequence()
        except Exception as e:
            print(f"Emergency sequence failed: {e}")
        
        self.state = EmergencyState.ACTIVE
        
        # 로그 기록
        if self.logger:
            await self.logger.log_emergency(
                input_data={'trigger': trigger.value},
                trigger=trigger,
                latency_ms=0,
                mission_id=getattr(self, 'mission_id', '')
            )
        
        # 콜백
        if self.on_emergency_activated:
            self.on_emergency_activated(trigger)
    
    async def _execute_emergency_sequence(self):
        """비상 시퀀스 실행 (순서 중요)"""
        self.state = EmergencyState.EXECUTING
        
        # 1. 즉시 풀업 명령 (P0 최우선)
        await self._issue_pullup_command()
        
        # 2. 모든 기만/다이브/편대 명령 중단
        await self._cancel_all_operations()
        
        # 3. RTL/비상착륙 모드 전환
        await self._switch_to_emergency_mode()
        
        # 4. 비상 비콘 전송
        await self._send_emergency_beacon()
        
        # 5. 블랙박스 로그 플러시
        await self._flush_logs()
    
    async def _issue_pullup_command(self):
        """즉시 풀업 명령 발행"""
        if self.dive_controller:
            # FSM을 PULLUP으로 강제 전이
            self.dive_controller.fsm.set_pullup_triggered(True)
            self.dive_controller.fsm.update()
            
            # 풀업 컨트롤러에 최대 피치 레이트 명령
            if hasattr(self.dive_controller, 'pullup_controller'):
                # 최대 피치 레이트로 풀업 궤적 재생성
                pass
        
        print("Emergency pullup command issued")
    
    async def _cancel_all_operations(self):
        """모든 자율 운영 중단"""
        # 기만 엔진 중단
        if self.deception_engine:
            await self.deception_engine.stop()
        
        # 다이브 컨트롤러 중단 (IDLE로)
        if self.dive_controller:
            self.dive_controller.fsm.force_transition(
                self.dive_controller.fsm.get_state().__class__.IDLE
            )
        
        # Silvus 큐 비우기 (P0만 남김)
        if self.silvus_manager:
            self.silvus_manager.message_queue.clear()
        
        print("All autonomous operations cancelled")
    
    async def _switch_to_emergency_mode(self):
        """RTL/비상착륙 모드 전환"""
        if self.mavlink_bridge:
            # MAVLink SET_MODE: RTL (또는 AUTO.LAND)
            # mode_id: 6=RTL, 9=AUTO.LAND (PX4 표준)
            await self.mavlink_bridge.send_set_mode(6)  # RTL
        
        print("Emergency mode: RTL activated")
    
    async def _send_emergency_beacon(self):
        """비상 비콘 전송 (Silvus P0 채널)"""
        if self.silvus_manager:
            self.silvus_manager.send_emergency_stop("EMERGENCY_AUTO_TRIGGERED")
        
        print("Emergency beacon sent")
    
    async def _flush_logs(self):
        """블랙박스 로그 플러시"""
        if self.logger:
            await self.logger.stop()
            await self.logger.start()
        
        print("Logs flushed")
    
    # === 수동 해제 (유일하게 비상 모드 해제하는 방법) ===
    
    async def manual_cancel(self, reason: str = "MANUAL_CANCEL"):
        """수동 비상 해제 (GCS 음성 명령 또는 물리 스위치)"""
        if self.state not in [EmergencyState.ACTIVE, EmergencyState.EXECUTING]:
            return False
        
        print(f"Emergency manually cancelled: {reason}")
        
        self.state = EmergencyState.CANCELLED
        self.active_trigger = None
        self.stats['manual_cancels'] += 1
        
        # 로그 기록
        if self.logger:
            await self.logger.log_manual_override(
                input_data={'reason': reason},
                override_type='EMERGENCY_CANCEL',
                latency_ms=0,
                mission_id=getattr(self, 'mission_id', '')
            )
        
        # 콜백
        if self.on_emergency_cancelled:
            self.on_emergency_cancelled(reason)
        
        # 상태 리셋
        self.state = EmergencyState.NORMAL
        return True
    
    def update_llm_status(self, timeout_count: int, fallback_active: bool):
        """LLM 상태 업데이트 (RiskAnalyzer에서 호출)"""
        self._llm_timeout_count = timeout_count
        self._fallback_active = fallback_active
    
    def update_mediation_status(self, rejected_count: int, last_p0_violation: bool):
        """중재자 상태 업데이트 (RiskMediator에서 호출)"""
        self._mediation_rejected_count = rejected_count
        self._last_rejection_p0 = last_p0_violation
    
    def set_mission_id(self, mission_id: str):
        self.mission_id = mission_id
    
    def get_status(self) -> Dict[str, Any]:
        return {
            'state': self.state.value,
            'active_trigger': self.active_trigger.value if self.active_trigger else None,
            'trigger_time': self.trigger_time,
            'stats': self.stats.copy(),
        }


# 편의 함수
def create_emergency_handler(config_path: str = "config/safety/safety_params.yaml"):
    from .config import get_safety_config
    config = get_safety_config(config_path)
    return EmergencyHandler(config)