"""Phase 6: 안전 게이트 통합 (Dive/Deception/Silvus 연동)"""

import asyncio
import time
from typing import Dict, List, Optional, Any, Callable

from safety.config import get_safety_config, SafetyGateConfig
from safety.models import (
    RiskAnalysis, MediationDecision, SafetyGateStatus, SafetyViolation,
)
from deception.models import LinkQuality
from deception.models import DeceptionCommand, ThreatAssessment
from dive.trajectory.models import VehicleState
from safety.risk_analyzer import RiskAnalyzer
from safety.risk_mediator import RiskMediator
from safety.ltl_checker import LTLSafetyChecker
from safety.emergency_handler import EmergencyHandler
from safety.safety_logger import SafetyLogger, get_safety_logger


class SafetyGateIntegrator:
    """
    안전 게이트 통합기 (Phase 4/5/8 연동)
    
    구성요소 통합:
    - RiskAnalyzer: 2Hz 위험 분석
    - RiskMediator: 5Hz 중재
    - LTLSafetyChecker: LTL 검증
    - EmergencyHandler: 비상 처리
    - SafetyLogger: 감사 로그
    
    연동 대상:
    - Phase 4: DiveController, PullupController, DiveFSM
    - Phase 5: DeceptionEngine, ThreatAssessmentEngine, SilvusManager
    - Phase 8: APFVOCore (충돌회피)
    """
    
    def __init__(self, config: SafetyGateConfig = None):
        self.config = config or get_safety_config()
        
        # 핵심 컴포넌트
        self.risk_analyzer = RiskAnalyzer(self.config)
        self.risk_mediator = RiskMediator(self.config, self.risk_analyzer)
        self.ltl_checker = LTLSafetyChecker(self.config)
        self.emergency_handler = EmergencyHandler(self.config)
        self.logger: Optional[SafetyLogger] = None
        
        # 외부 시스템 참조 (나중에 주입)
        self.dive_controller = None
        self.deception_engine = None
        self.threat_engine = None
        self.silvus_manager = None
        self.apf_vo_core = None
        
        # 상태
        self.running = False
        self.main_task: Optional[asyncio.Task] = None
        self.mission_id = ""
        
        # 안전 게이트 상태 (MAVLink 30007 발행용)
        self.gate_status = SafetyGateStatus()
        
        # 컴포넌트 간 연결
        self._wire_components()
        
        # 통계
        self.stats = {
            'sync_cycles': 0,
            'status_publishes': 0,
            'dive_syncs': 0,
            'deception_syncs': 0,
            'silvus_syncs': 0,
            'apfvo_syncs': 0,
        }
    
    def _wire_components(self):
        """컴포넌트 간 콜백 연결"""
        # RiskAnalyzer → RiskMediator
        # (RiskMediator가 RiskAnalyzer의 get_latest_analysis() 호출)
        
        # RiskMediator → EmergencyHandler
        self.risk_mediator.emergency_handler = self.emergency_handler
        
        # EmergencyHandler 의존성 주입
        self.emergency_handler.set_dependencies(
            dive_controller=self.dive_controller,
            deception_engine=self.deception_engine,
            silvus_manager=self.silvus_manager,
            mavlink_bridge=self._get_mavlink_bridge(),
            logger=self.logger
        )
        
        # EmergencyHandler 콜백
        self.emergency_handler.on_emergency_activated = self._on_emergency_activated
        self.emergency_handler.on_emergency_cancelled = self._on_emergency_cancelled
    
    def _get_mavlink_bridge(self):
        """MAVLink 브릿지 가져오기 (SilvusManager에서)"""
        if self.silvus_manager and hasattr(self.silvus_manager, 'mavlink_bridge'):
            return self.silvus_manager.mavlink_bridge
        return None
    
    def set_external_systems(self, dive_controller=None, deception_engine=None,
                            threat_engine=None, silvus_manager=None, apf_vo_core=None):
        """외부 시스템 참조 설정"""
        self.dive_controller = dive_controller
        self.deception_engine = deception_engine
        self.threat_engine = threat_engine
        self.silvus_manager = silvus_manager
        self.apf_vo_core = apf_vo_core
        
        # 의존성 재연결
        self.emergency_handler.set_dependencies(
            dive_controller=dive_controller,
            deception_engine=deception_engine,
            silvus_manager=silvus_manager,
            mavlink_bridge=self._get_mavlink_bridge(),
            logger=self.logger
        )
    
    async def start(self, mission_id: str = ""):
        """통합기 시작"""
        if self.running:
            return
        
        self.mission_id = mission_id or f"mission_{int(time.time())}"
        
        # 로거 초기화
        self.logger = await get_safety_logger(self.config)
        
        # 미션 ID 전파
        self.risk_analyzer.set_mission_id(self.mission_id)
        self.risk_mediator.mission_id = self.mission_id
        self.ltl_checker.mission_id = self.mission_id
        self.emergency_handler.set_mission_id(self.mission_id)
        
        # 컴포넌트 시작
        await self.risk_analyzer.start()
        await self.risk_mediator.start()
        await self.emergency_handler.start()
        
        # 메인 동기화 루프
        self.running = True
        self.main_task = asyncio.create_task(self._sync_loop())
    
    async def stop(self):
        """통합기 정지"""
        self.running = False
        
        if self.main_task:
            self.main_task.cancel()
            try:
                await self.main_task
            except asyncio.CancelledError:
                pass
        
        await self.risk_analyzer.stop()
        await self.risk_mediator.stop()
        await self.emergency_handler.stop()
        
        if self.logger:
            await self.logger.stop()
    
    async def _sync_loop(self):
        """메인 동기화 루프 (10Hz) - 모든 하위 시스템 데이터 수집 및 동기화"""
        while self.running:
            start = time.time()
            try:
                await self._collect_and_sync()
            except Exception as e:
                print(f"SafetyGateIntegrator sync error: {e}")
            
            elapsed = time.time() - start
            await asyncio.sleep(max(0, 0.1 - elapsed))  # 10Hz
    
    async def _collect_and_sync(self):
        """외부 시스템 데이터 수집 → 내부 컴포넌트 동기화"""
        self.stats['sync_cycles'] += 1
        
        # 1. VehicleState 수집 (DiveController에서)
        vehicle_state = None
        if self.dive_controller:
            vehicle_state = getattr(self.dive_controller, 'current_vehicle_state', None)
            self.stats['dive_syncs'] += 1
        
        # 2. DeceptionCommand 수집 (DeceptionEngine에서)
        deception_cmd = None
        if self.deception_engine:
            deception_cmd = self.deception_engine.active_command
            self.stats['deception_syncs'] += 1
        
        # 3. ThreatAssessment 수집 (ThreatAssessmentEngine에서)
        threat_assessment = None
        if self.threat_engine:
            threat_assessment = self.threat_engine.get_latest_assessment()
            self.stats['deception_syncs'] += 1
        
        # 4. APF+VO 상태 수집 (충돌회피에서)
        apf_vo_status = {'status': 'SAFE'}
        if self.apf_vo_core:
            # TODO: APFVOCore에서 현재 안전 상태 가져오기
            apf_vo_status = {'status': 'SAFE'}  # 임시
            self.stats['apfvo_syncs'] += 1
        
        # 5. LinkQuality 수집 (SilvusManager에서)
        link_quality = LinkQuality()
        if self.silvus_manager:
            lq = self.silvus_manager.link_monitor.get_current_quality()
            if lq:
                link_quality = lq
            self.stats['silvus_syncs'] += 1
        
        # 6. RiskAnalyzer 입력 업데이트
        if vehicle_state:
            self.risk_analyzer.update_input(
                vehicle_state=vehicle_state,
                deception_command=deception_cmd,
                threat_assessment=threat_assessment,
                apf_vo_status=apf_vo_status,
                link_quality=link_quality,
                llm_timeout_count=self.risk_analyzer._consecutive_timeouts,
                fallback_active=self.risk_analyzer._consecutive_timeouts >= self.config.fallback_threshold
            )
        
        # 7. RiskMediator에 명령 제출 (Dive/Deception에서)
        if self.dive_controller and self.dive_controller.current_traj:
            # 다이브 궤적 기반 명령
            self.risk_mediator.submit_command(
                priority=1, source="DiveController",
                command_type="trajectory", params={'trajectory': 'active'},
                command_id=f"dive_{time.time()}"
            )
        
        if self.deception_engine and self.deception_engine.active_command:
            cmd = self.deception_engine.active_command
            self.risk_mediator.submit_command(
                priority=1, source="DeceptionEngine",
                command_type="deception", params=cmd.to_dict(),
                command_id=f"deception_{cmd.sequence_id}"
            )
        
        # 8. LTL 검증 수행 (VehicleState → SystemState 변환)
        if vehicle_state:
            system_state = self._vehicle_state_to_system_state(
                vehicle_state, deception_cmd, threat_assessment, 
                apf_vo_status, link_quality
            )
            ltl_violations = self.ltl_checker.check_step(system_state)
            
            # LTL 위반 시 EmergencyHandler 업데이트
            if ltl_violations:
                self.emergency_handler.update_mediation_status(
                    self.risk_mediator.rejected_count,
                    any(v.severity.value == 'CRITICAL' for v in ltl_violations)
                )
        
        # 9. 안전 게이트 상태 업데이트
        self._update_gate_status()
        
        # 10. MAVLink 상태 발행 (1Hz)
        if self.stats['sync_cycles'] % 10 == 0:
            await self._publish_gate_status()
    
    def _vehicle_state_to_system_state(self, vehicle_state: VehicleState,
                                       deception_cmd: Optional[DeceptionCommand],
                                       threat_assessment: Optional[ThreatAssessment],
                                       apf_vo_status: Dict[str, Any],
                                       link_quality: LinkQuality):
        """VehicleState → SystemState 변환 (LTL 검증용)"""
        from safety.models import SystemState
        import numpy as np
        
        # APF+VO 상태 해석
        collision_imminent = apf_vo_status.get('status') == 'CRITICAL'
        
        # 속도/각도 위반 체크
        speed = np.linalg.norm(vehicle_state.velocity)
        max_speed = getattr(self.config, 'max_dive_speed_mps', 80.0)
        speed_violation = speed > max_speed
        
        v_horiz = np.linalg.norm(vehicle_state.velocity[:2])
        v_down = vehicle_state.velocity[2]
        angle_violation = False
        if v_horiz > 0:
            dive_angle = np.arctan2(abs(v_down), v_horiz)
            max_angle = np.deg2rad(getattr(self.config, 'max_dive_angle_deg', 80.0))
            angle_violation = dive_angle > max_angle
        
        altitude_bucket = int(abs(float(vehicle_state.position[2])) // self.config.abstraction.altitude_bucket_m)
        speed_bucket = int(speed // self.config.abstraction.speed_bucket_mps)
        angle_bucket = int(np.rad2deg(np.arctan2(abs(v_down), max(v_horiz, 1e-9))) // self.config.abstraction.angle_bucket_deg)

        return SystemState(
            position=vehicle_state.position,
            velocity=vehicle_state.velocity,
            attitude=vehicle_state.attitude,
            battery_pct=getattr(vehicle_state, 'battery_pct', 80.0),
            altitude_bucket=altitude_bucket,
            speed_bucket=speed_bucket,
            angle_bucket=angle_bucket,
            link_per=link_quality.per_pct,
            link_rssi=link_quality.rssi_dbm,
            collision_imminent=collision_imminent,
            pullup_triggered=getattr(vehicle_state, 'pullup_triggered', False),
            pullup_complete=getattr(vehicle_state, 'pullup_complete', False),
            link_lost=link_quality.per_pct > 90,
            link_restored=link_quality.per_pct < 10 and link_quality.per_pct > 0,
            battery_critical=getattr(vehicle_state, 'battery_pct', 80.0) < 15,
            emergency_land=False,
            deception_active=deception_cmd is not None,
            speed_violation=bool(speed_violation),
            angle_violation=bool(angle_violation),
            timestamp=time.time()
        )
    
    def _update_gate_status(self):
        """안전 게이트 상태 업데이트"""
        risk_analysis = self.risk_analyzer.get_latest_analysis()
        mediation = self.risk_mediator.get_latest_decision()
        
        self.gate_status = SafetyGateStatus(
            risk_analysis=risk_analysis,
            mediation_decision=mediation,
            emergency_active=self.emergency_handler.state.value == 'ACTIVE',
            emergency_trigger=self.emergency_handler.active_trigger,
            fallback_mode=self.risk_analyzer._consecutive_timeouts >= self.config.fallback_threshold,
            llm_healthy=self.risk_analyzer._llm_client is not None and self.risk_analyzer._consecutive_timeouts == 0,
            ltl_violations_count=len(self.ltl_checker.violation_history),
            timestamp=time.time(),
            mission_id=self.mission_id
        )
    
    async def _publish_gate_status(self):
        """MAVLink로 안전 게이트 상태 발행"""
        if self.silvus_manager and self.silvus_manager.on_link_quality_tx:
            # SAFETY_GATE_STATUS (ID 30007) 발행
            self.silvus_manager.mavlink_bridge.send_safety_gate_status(self.gate_status)
            self.stats['status_publishes'] += 1
    
    def _on_emergency_activated(self, trigger):
        """비상 활성화 콜백"""
        print(f"SafetyGate: Emergency activated by {trigger.value}")
        # 모든 자율 기능 즉시 중단
        if self.deception_engine:
            asyncio.create_task(self.deception_engine.stop())
        if self.dive_controller:
            self.dive_controller.fsm.force_transition(
                self.dive_controller.fsm.get_state().__class__.EMERGENCY
            )
    
    def _on_emergency_cancelled(self, reason):
        """비상 해제 콜백"""
        print(f"SafetyGate: Emergency cancelled: {reason}")
        # 수동 재시작 필요
    
    def get_status(self) -> Dict[str, Any]:
        return {
            'running': self.running,
            'mission_id': self.mission_id,
            'gate_status': self.gate_status.to_dict(),
            'risk_analyzer': self.risk_analyzer.get_stats(),
            'risk_mediator': self.risk_mediator.get_stats(),
            'ltl_checker': self.ltl_checker.get_stats(),
            'emergency_handler': self.emergency_handler.get_status(),
            'logger': self.logger.get_stats() if self.logger else {},
            'stats': self.stats.copy(),
        }


# 편의 함수
def create_safety_gate(config_path: str = "config/safety/safety_params.yaml") -> SafetyGateIntegrator:
    from safety.config import get_safety_config
    config = get_safety_config(config_path)
    return SafetyGateIntegrator(config)