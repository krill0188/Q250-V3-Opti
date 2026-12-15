"""Phase 5: 기만 엔진 (FR-02)"""

import asyncio
import time
from typing import Dict, List, Optional, Any
import numpy as np
from numpy.typing import NDArray

from .config import get_deception_config, DeceptionConfig
from .models import (
    ThreatAssessment, DeceptionCommand, DeceptionPattern, ThreatType,
    ThreatTrack, MessagePriority, DeceptionLogEntry, MavlinkCustomMsg
)
from dive.trajectory.models import DiveTrajectory
from dive.patterns import get_pattern, PatternParams
from dive.dive_controller import DiveController


class DeceptionEngine:
    """
    기만 엔진 - 5Hz 비동기 실행
    
    기능:
    - ThreatAssessment 수신 → 최적 패턴/파라미터 결정
    - PatternParams 생성 (위협 파라미터 반영: 거리 기반 반경/턴레이트 조정)
    - Multi-Pulse 시퀀스 생성 (CL-07 시드 관리)
    - DeceptionCommand 발행 (타임스탬프 동기화)
    - 기만 효과 로그 기록
    """
    
    def __init__(self, config: DeceptionConfig = None, 
                 dive_controller: DiveController = None):
        self.config = config or get_deception_config()
        self.deception_config = self.config.deception
        self.dive_controller = dive_controller
        
        # RNG (결정론성용)
        self._rng = np.random.default_rng(self.config.determinism.mission_seed_base)
        self._mission_seed = self.config.determinism.mission_seed_base
        
        # 현재 상태
        self.current_assessment: Optional[ThreatAssessment] = None
        self.active_command: Optional[DeceptionCommand] = None
        self.sequence_counter = 0
        
        # 실행 상태
        self.running = False
        self.task: Optional[asyncio.Task] = None
        
        # 콜백
        self.on_command: Optional[callable] = None  # (DeceptionCommand) -> None
        self.on_log: Optional[callable] = None      # (DeceptionLogEntry) -> None
        
        # 미션 ID
        self.mission_id = ""
    
    def set_mission_id(self, mission_id: str):
        """미션 ID 설정 (시드 파생용)"""
        self.mission_id = mission_id
        # 미션별 시드 파생
        seed_hash = hash(mission_id) & 0xFFFFFFFF
        self._mission_seed = (self.config.determinism.mission_seed_base + seed_hash) & 0xFFFFFFFF
        self._rng = np.random.default_rng(self._mission_seed)
    
    def on_threat_assessment(self, assessment: ThreatAssessment):
        """위협 평가 수신 콜백 (ThreatAssessmentEngine에서 호출)"""
        self.current_assessment = assessment
    
    async def start(self):
        """엔진 시작"""
        if self.running:
            return
        self.running = True
        self.task = asyncio.create_task(self._run_loop())
    
    async def stop(self):
        """엔진 정지"""
        self.running = False
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
        # 활성 기만 중단
        if self.active_command:
            await self._cancel_deception()
    
    async def _run_loop(self):
        """5Hz 메인 루프"""
        interval = 1.0 / self.deception_config.engine_hz  # 0.2s
        while self.running:
            start = time.time()
            try:
                await self._process_cycle()
            except Exception as e:
                print(f"DeceptionEngine error: {e}")
            
            elapsed = time.time() - start
            await asyncio.sleep(max(0, interval - elapsed))
    
    async def _process_cycle(self):
        """단일 사이클 처리"""
        if not self.current_assessment:
            return
        
        assessment = self.current_assessment
        
        # 이미 활성 기만이 있고 같은 평가라면 스킵 (중복 방지)
        if (self.active_command and 
            self.active_command.threat_assessment_id == id(assessment)):
            return
        
        # 추천 패턴이 NONE이면 기만 불필요
        if assessment.recommended_pattern == DeceptionPattern.NONE:
            return
        
        # 기만 명령 생성
        command = self._generate_command(assessment)
        
        # 다이브 컨트롤러에 주입
        if self.dive_controller:
            await self.dive_controller.handle_deception_command(command)
        
        # 콜백 발행
        if self.on_command:
            self.on_command(command)
        
        # 로그 기록
        await self._log_deception(command, assessment)
    
    def _generate_command(self, assessment: ThreatAssessment) -> DeceptionCommand:
        """위협 평가 → 기만 명령 생성"""
        self.sequence_counter += 1
        
        # 기본 파라미터 (위협 거리/속도 반영)
        primary_threat = None
        for t in assessment.threats:
            if t.track_id == assessment.primary_threat_id:
                primary_threat = t
                break
        
        params = self._compute_pattern_params(assessment.recommended_pattern, primary_threat)
        
        # Multi-Pulse인 경우 시퀀스 ID 부여
        sequence_id = 0
        if assessment.recommended_pattern == DeceptionPattern.MULTI_PULSE:
            sequence_id = self.sequence_counter
        
        command = DeceptionCommand(
            pattern=assessment.recommended_pattern,
            params=params,
            duration_s=assessment.deception_duration_s,
            start_time=time.time() + 0.05,  # 50ms 후 시작 (동기화 버퍼)
            pullup_linked=assessment.pullup_linked,
            priority=MessagePriority.P1_DECEPTION,
            sequence_id=sequence_id,
            mission_id=self.mission_id,
            threat_assessment_id=id(assessment)
        )
        
        self.active_command = command
        return command
    
    def _compute_pattern_params(self, pattern: DeceptionPattern, 
                                threat: Optional[ThreatTrack]) -> Dict[str, Any]:
        """위협 정보 기반 패턴 파라미터 계산 (CL-03)"""
        params = {}
        
        if threat is None:
            return params
        
        range_m = threat.range_m
        closure_rate = threat.closure_rate_mps
        
        # 거리 기반 파라미터 조정
        if pattern == DeceptionPattern.SPIRAL_DIVE:
            # 근접할수록 반경 축소, 턴레이트 증가
            params['radius_m'] = max(30.0, min(200.0, range_m * 0.3))
            params['turn_rate_dps'] = max(10.0, min(40.0, 20.0 + closure_rate * 0.5))
            params['descent_rate_mps'] = max(5.0, min(20.0, 10.0 + closure_rate * 0.2))
            
        elif pattern == DeceptionPattern.SINE_DIVE:
            # 고주파로 근접 위협 교란
            params['amplitude_deg'] = max(10.0, min(40.0, 20.0 + closure_rate * 0.3))
            params['frequency_hz'] = max(0.3, min(2.0, 0.5 + closure_rate * 0.05))
            params['descent_rate_mps'] = max(5.0, min(20.0, 10.0 + closure_rate * 0.2))
            
        elif pattern == DeceptionPattern.RANDOM_JINK:
            # 근접 시 더 급격한 기동
            params['max_angle_change_deg'] = max(15.0, min(50.0, 30.0 + closure_rate * 0.4))
            params['min_segment_s'] = max(0.5, min(2.0, 1.0 - closure_rate * 0.02))
            params['descent_rate_mps'] = max(5.0, min(20.0, 10.0 + closure_rate * 0.2))
            
        elif pattern == DeceptionPattern.FAKE_CRASH:
            # IR 위협에 특화: 급강하 각도 최대화
            params['dive_angle_deg'] = max(60.0, min(85.0, 80.0))
            params['duration_s'] = max(2.0, min(5.0, 3.0))
            params['pullup_alt_m'] = max(30.0, min(60.0, 40.0))
            
        elif pattern == DeceptionPattern.MULTI_PULSE:
            # 위협 유형에 따른 시퀀스 구성
            if threat.threat_type == ThreatType.RADAR:
                params['pattern_sequence'] = ['spiral_dive', 'sine_dive', 'random_jink']
            elif threat.threat_type == ThreatType.IR:
                params['pattern_sequence'] = ['fake_crash', 'spiral_dive', 'sine_dive']
            elif threat.threat_type == ThreatType.OPTICAL:
                params['pattern_sequence'] = ['random_jink', 'spiral_dive', 'sine_dive']
            else:
                params['pattern_sequence'] = ['spiral_dive', 'sine_dive', 'random_jink']
            
            params['pulse_count'] = len(params['pattern_sequence'])
            params['pulse_interval_s'] = max(1.0, min(3.0, 
                assessment.deception_duration_s / params['pulse_count']))
        
        return params
    
    async def _log_deception(self, command: DeceptionCommand, 
                            assessment: ThreatAssessment):
        """기만 실행 로그 기록"""
        if not self.deception_config.logger.enabled:
            return
        
        primary = None
        for t in assessment.threats:
            if t.track_id == assessment.primary_threat_id:
                primary = t
                break
        
        # 효과 추정 (시뮬레이션용)
        effectiveness = self._estimate_effectiveness(
            primary.threat_type if primary else ThreatType.UNKNOWN,
            command.pattern
        )
        
        log_entry = DeceptionLogEntry(
            timestamp=command.start_time,
            mission_id=self.mission_id,
            sequence_id=command.sequence_id,
            threat_type=primary.threat_type if primary else ThreatType.UNKNOWN,
            threat_range_m=primary.range_m if primary else 0.0,
            threat_closure_rate=primary.closure_rate_mps if primary else 0.0,
            pattern=command.pattern,
            params=command.params,
            duration_s=command.duration_s,
            pullup_triggered=False,  # 풀업 발생 시 업데이트
            pullup_time_s=0.0,
            effectiveness_estimate=effectiveness,
            constraints_violated=[],
            vo_warnings=[]
        )
        
        # 마지막 로그 엔트리 저장 (풀업 시 업데이트용)
        self._last_log_entry = log_entry
        
        if self.on_log:
            self.on_log(log_entry)
    
    def _estimate_effectiveness(self, threat_type: ThreatType, 
                               pattern: DeceptionPattern) -> float:
        """기만 효과 추정 (CL-08 모델)"""
        key = f"{threat_type.value},{pattern.value}"
        scores = self.deception_config.deception_effectiveness
        
        # scores.scores 딕셔너리에서 조회
        if hasattr(scores, 'scores') and key in scores.scores:
            return scores.scores[key]
        
        return scores.default if hasattr(scores, 'default') else 0.15
    
    async def _cancel_deception(self):
        """활성 기만 중단 (풀업 트리거 시 호출)"""
        if not self.active_command:
            return
        
        # 다이브 컨트롤러에 중단 명령
        if self.dive_controller:
            await self.dive_controller.handle_deception_command(
                DeceptionCommand(
                    pattern=DeceptionPattern.NONE,
                    params={},
                    duration_s=0,
                    start_time=time.time(),
                    pullup_linked=True,
                    priority=MessagePriority.P0_EMERGENCY,
                    mission_id=self.mission_id
                )
            )
        
        # 로그 업데이트 (풀업 발생)
        if self.on_log and hasattr(self, '_last_log_entry'):
            self._last_log_entry.pullup_triggered = True
            self._last_log_entry.pullup_time_s = time.time() - self._last_log_entry.timestamp
        
        self.active_command = None
    
    def get_status(self) -> Dict[str, Any]:
        """엔진 상태 반환"""
        return {
            'running': self.running,
            'mission_id': self.mission_id,
            'sequence_counter': self.sequence_counter,
            'current_assessment': self.current_assessment.to_dict() if self.current_assessment else None,
            'active_command': self.active_command.to_dict() if self.active_command else None,
        }


# 편의 함수: 기만 엔진 + 다이브 컨트롤러 통합 생성
def create_deception_system(dive_controller: DiveController = None,
                           config_path: str = "config/deception/deception_params.yaml") \
        -> "tuple[ThreatAssessmentEngine, DeceptionEngine]":
    """위협 평가 + 기만 엔진 통합 생성"""
    from .threat_assessment import ThreatAssessmentEngine
    from .config import get_deception_config
    
    config = get_deception_config(config_path)
    
    threat_engine = ThreatAssessmentEngine(config)
    deception_engine = DeceptionEngine(config, dive_controller)
    
    # 연동: 위협 평가 → 기만 엔진
    threat_engine.on_assessment = deception_engine.on_threat_assessment
    
    return threat_engine, deception_engine