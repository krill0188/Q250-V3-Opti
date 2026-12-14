"""Phase 5: 기만-다이브 조정자 (FR-04)"""

import asyncio
import time
from typing import Dict, List, Optional, Any, Callable
from dataclasses import dataclass

from deception.config import get_deception_config, DeceptionConfig
from deception.models import (
    ThreatAssessment, DeceptionCommand, DeceptionPattern, ThreatTrack,
    MessagePriority, DeceptionLogEntry
)
from deception.threat_assessment import ThreatAssessmentEngine
from deception.deception_engine import DeceptionEngine
from deception.deception_validator import DeceptionValidator
from deception.deception_logger import DeceptionLogger, get_deception_logger
from dive.dive_controller import DiveController, DiveCommand
from dive.trajectory.models import DiveTrajectory
from dive.patterns import get_pattern, PatternParams
from swarm.silvus_manager import SilvusManager


class DeceptionDiveCoordinator:
    """
    기만-다이브 조정자 (FR-04)
    
    기능:
    - DiveController + DeceptionEngine 상태 동기화
    - 기만 명령 → 다이브 컨트롤러 주입 (handle_deception_command)
    - 풀업 트리거 시 기만 즉시 중단 로직
    - 기만 효과 피드백: 로그 → 위협 평가 가중치 조정
    - SilvusManager 연동: 위협/기만/로그 메시지 송수신
    """
    
    def __init__(self, config: DeceptionConfig = None, 
                 dive_controller: DiveController = None,
                 silvus_manager: SilvusManager = None):
        self.config = config or get_deception_config()
        self.dive_controller = dive_controller
        self.silvus_manager = silvus_manager
        
        # 서브 시스템
        self.threat_engine = ThreatAssessmentEngine(self.config)
        self.deception_engine = DeceptionEngine(self.config, self.dive_controller)
        self.validator = DeceptionValidator(self.config)
        self.logger: Optional[DeceptionLogger] = None
        
        # 상태
        self.running = False
        self.main_task: Optional[asyncio.Task] = None
        self.mission_id = ""
        
        # 기만 활성 상태
        self.deception_active = False
        self.current_deception_cmd: Optional[DeceptionCommand] = None
        
        # 풀업 연동
        self.pullup_triggered = False
        
        # 통계
        self.stats = {
            'deception_starts': 0,
            'deception_stops': 0,
            'pullup_interrupts': 0,
            'validation_failures': 0,
            'silvus_tx': 0,
            'silvus_rx': 0,
        }
    
    async def start(self, mission_id: str = ""):
        """조정자 시작"""
        if self.running:
            return
        
        self.mission_id = mission_id or f"mission_{int(time.time())}"
        
        # 로거 초기화
        self.logger = await get_deception_logger(self.config)
        
        # 미션 ID 설정
        self.threat_engine.set_mission_id(self.mission_id)
        self.deception_engine.set_mission_id(self.mission_id)
        
        # 콜백 연결
        self.threat_engine.on_assessment = self._on_threat_assessment
        self.deception_engine.on_command = self._on_deception_command
        self.deception_engine.on_log = self._on_deception_log
        
        # Silvus 연동
        if self.silvus_manager:
            self.silvus_manager.on_threat_assessment_tx = self._silvus_send_threat
            self.silvus_manager.on_deception_command_tx = self._silvus_send_deception
            self.silvus_manager.on_deception_log_tx = self._silvus_send_log
            self.silvus_manager.on_threat_assessment_rx = self._silvus_recv_threat
            self.silvus_manager.on_deception_command_rx = self._silvus_recv_deception
        
        # 서브 시스템 시작
        await self.threat_engine.start()
        await self.deception_engine.start()
        
        # 메인 루프
        self.running = True
        self.main_task = asyncio.create_task(self._run_loop())
    
    async def stop(self):
        """조정자 정지"""
        self.running = False
        
        if self.main_task:
            self.main_task.cancel()
            try:
                await self.main_task
            except asyncio.CancelledError:
                pass
        
        await self.deception_engine.stop()
        await self.threat_engine.stop()
        
        if self.logger:
            await self.logger.stop()
    
    async def _run_loop(self):
        """메인 조정 루프 (10Hz)"""
        while self.running:
            start = time.time()
            try:
                # 풀업 트리거 확인 (다이브 컨트롤러에서)
                if self.dive_controller:
                    fsm_state = self.dive_controller.fsm.get_state()
                    # PULLUP 상태 진입 시 기만 중단
                    if fsm_state.name == 'PULLUP' and not self.pullup_triggered:
                        self.pullup_triggered = True
                        await self._handle_pullup_trigger()
                    
                    # IDLE 복귀 시 풀업 플래그 리셋
                    if fsm_state.name == 'IDLE':
                        self.pullup_triggered = False
                
                # 주기적 상태 동기화
                await self._sync_status()
                
            except Exception as e:
                print(f"DeceptionDiveCoordinator error: {e}")
            
            elapsed = time.time() - start
            await asyncio.sleep(max(0, 0.1 - elapsed))  # 10Hz
    
    # === 콜백 핸들러 ===
    
    def _on_threat_assessment(self, assessment: ThreatAssessment):
        """위협 평가 수신 (ThreatAssessmentEngine → DeceptionEngine)"""
        # Silvus로 전송
        if self.silvus_manager:
            self.silvus_manager.send_threat_assessment(assessment)
            self.stats['silvus_tx'] += 1
    
    def _on_deception_command(self, command: DeceptionCommand):
        """기만 명령 생성됨 (DeceptionEngine → DiveController)"""
        self.current_deception_cmd = command
        self.deception_active = True
        self.stats['deception_starts'] += 1
        
        # 검증 레이어 통과
        if self.dive_controller and self.dive_controller.current_traj:
            base_traj = self.dive_controller.current_traj
            # VehicleState 필요 (다이브 컨트롤러에서 가져오기)
            vehicle_state = None  # TODO: 다이브 컨트롤러에서 현재 상태 가져오기
            
            validation = self.validator.validate(command, base_traj, vehicle_state)
            
            if not validation.is_valid:
                self.stats['validation_failures'] += 1
                print(f"Deception validation failed: {validation.violations}")
                # 치명적 위반 시 기만 취소
                if validation.has_critical_violation():
                    await self._cancel_deception("Validation failed")
                    return
                
                # 클램핑된 궤적 사용
                if validation.clamped_trajectory:
                    base_traj = validation.clamped_trajectory
        
        # 다이브 컨트롤러에 주입
        if self.dive_controller:
            await self.dive_controller.handle_deception_command(command)
        
        # Silvus로 전송
        if self.silvus_manager:
            self.silvus_manager.send_deception_command(command)
            self.stats['silvus_tx'] += 1
    
    def _on_deception_log(self, log_entry: DeceptionLogEntry):
        """기만 로그 기록"""
        if self.logger:
            self.logger.log(log_entry)
        
        # Silvus로 전송 (배치)
        if self.silvus_manager:
            self.silvus_manager.send_deception_log(log_entry)
            self.stats['silvus_tx'] += 1
    
    # === Silvus 수신 핸들러 ===
    
    def _silvus_recv_threat(self, assessment: ThreatAssessment):
        """Silvus에서 위협 평가 수신 (동료기/지상국)"""
        self.stats['silvus_rx'] += 1
        # 로컬 위협 엔진에 병합 (향후 구현)
    
    def _silvus_recv_deception(self, command: DeceptionCommand):
        """Silvus에서 기만 명령 수신 (수동 오버라이드)"""
        self.stats['silvus_rx'] += 1
        # 수동 오버라이드는 최고 우선순위
        if self.dive_controller:
            asyncio.create_task(self.dive_controller.handle_deception_command(command))
    
    def _silvus_send_threat(self, assessment: ThreatAssessment):
        """SilvusManager → 전송 (콜백용)"""
        pass  # SilvusManager 내부에서 처리
    
    def _silvus_send_deception(self, command: DeceptionCommand):
        """SilvusManager → 전송 (콜백용)"""
        pass
    
    def _silvus_send_log(self, log_entry: DeceptionLogEntry):
        """SilvusManager → 전송 (콜백용)"""
        pass
    
    # === 풀업 트리거 처리 ===
    
    async def _handle_pullup_trigger(self):
        """풀업 트리거 발생 시 기만 즉시 중단"""
        print("Pullup triggered - cancelling active deception")
        self.stats['pullup_interrupts'] += 1
        await self._cancel_deception("Pullup triggered")
        
        # 풀업 연동 플래그가 있는 경우 추가 처리
        if self.current_deception_cmd and self.current_deception_cmd.pullup_linked:
            # 풀업 궤적 생성은 DiveController에서 처리
            pass
    
    async def _cancel_deception(self, reason: str):
        """기만 중단"""
        if not self.deception_active:
            return
        
        self.deception_active = False
        self.current_deception_cmd = None
        self.stats['deception_stops'] += 1
        
        # DeceptionEngine 중단
        await self.deception_engine._cancel_deception()
        
        # 다이브 컨트롤러에 NONE 패턴 전송
        if self.dive_controller:
            from ..deception.models import DeceptionCommand, DeceptionPattern, MessagePriority
            cancel_cmd = DeceptionCommand(
                pattern=DeceptionPattern.NONE,
                params={},
                duration_s=0,
                start_time=time.time(),
                pullup_linked=True,
                priority=MessagePriority.P0_EMERGENCY,
                mission_id=self.mission_id
            )
            await self.dive_controller.handle_deception_command(cancel_cmd)
        
        # Silvus로 긴급 정지 전송
        if self.silvus_manager:
            self.silvus_manager.send_emergency_stop(reason)
            self.stats['silvus_tx'] += 1
    
    # === 상태 동기화 ===
    
    async def _sync_status(self):
        """주기적 상태 동기화"""
        # 다이브 컨트롤러 상태 확인
        if self.dive_controller:
            fsm_state = self.dive_controller.fsm.get_state()
            
            # 기만 중인데 다이브가 IDLE이면 정리
            if self.deception_active and fsm_state.name == 'IDLE':
                await self._cancel_deception("Dive returned to IDLE")
    
    # === 외부 인터페이스 ===
    
    def inject_threat(self, threat_type, range_m, bearing_deg, speed_mps, duration_s):
        """외부에서 위협 주입 (테스트/시뮬용)"""
        from ..deception.models import ThreatType
        from ..deception.threat_assessment import inject_sim_threat
        return inject_sim_threat(
            self.threat_engine, threat_type, range_m, bearing_deg, speed_mps, duration_s
        )
    
    def get_status(self) -> Dict[str, Any]:
        """조정자 전체 상태"""
        return {
            'running': self.running,
            'mission_id': self.mission_id,
            'deception_active': self.deception_active,
            'current_deception': self.current_deception_cmd.to_dict() if self.current_deception_cmd else None,
            'pullup_triggered': self.pullup_triggered,
            'threat_engine': self.threat_engine.get_status() if hasattr(self.threat_engine, 'get_status') else {},
            'deception_engine': self.deception_engine.get_status(),
            'validator_stats': self.validator.get_stats(),
            'stats': self.stats.copy(),
        }


# 편의 함수
def create_coordinator(dive_controller: DiveController = None,
                      silvus_manager: SilvusManager = None,
                      config_path: str = "config/deception/deception_params.yaml") -> DeceptionDiveCoordinator:
    from ..deception.config import get_deception_config
    config = get_deception_config(config_path)
    return DeceptionDiveCoordinator(config, dive_controller, silvus_manager)