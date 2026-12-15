"""Phase 6: 위험 인식 중재자 (FR-02)"""

import asyncio
import time
from typing import Dict, List, Optional, Any
from dataclasses import dataclass

import numpy as np

from .config import get_safety_config, SafetyGateConfig
from .models import (
    RiskAnalysis, RecommendedAction, MediationDecision, RejectedCommand, ModifiedCommand,
    SafetyViolation
)
from deception.models import DeceptionCommand
from dive.trajectory.models import VehicleState
from .risk_analyzer import RiskAnalyzer
from .ltl_checker import LTLSafetyChecker
from .safety_logger import SafetyLogger, get_safety_logger


class RiskMediator:
    """
    위험 인식 중재자 (FR-02) - 5Hz 루프
    
    기능:
    - RiskAnalysis + 다중 소스 명령 (다이브/기만/충돌회피/수동) 입력
    - 우선순위 매트릭스 적용 (P0 안전 > P1 기만/다이브 > P2 텔레메트리)
    - 상충 명령 탐지 (벡터 내적 기반 방향 상충)
    - LTL 안전 속성 검증 연동
    - 승인/거부/수정 결정 출력
    """
    
    def __init__(self, config: SafetyGateConfig = None,
                 risk_analyzer: RiskAnalyzer = None,
                 ltl_checker: LTLSafetyChecker = None):
        self.config = config or get_safety_config()
        self.mediator_config = self.config  # SafetyGateConfig 직접 사용
        
        # 의존성
        self.risk_analyzer = risk_analyzer
        self.ltl_checker = ltl_checker
        
        # 상태
        self.latest_decision: Optional[MediationDecision] = None
        self.running = False
        self.task: Optional[asyncio.Task] = None
        
        # 결정론성
        self._rng = np.random.default_rng(self.config.determinism.mediator_seed_base)
        
        # 명령 큐 (우선순위별)
        self.command_queues = {
            0: [],  # P0: EmergencyHandler
            1: [],  # P1: DiveController, DeceptionEngine
            2: [],  # P2: SilvusManager, Telemetry
        }
        
        # 통계
        self.stats = {
            'total_cycles': 0,
            'approved': 0,
            'rejected': 0,
            'modified': 0,
            'escalated': 0,
            'conflicts_detected': 0,
            'avg_latency_ms': 0.0,
        }
        
        # 거부 카운터 (비상 트리거용)
        self.rejected_count = 0
        self.last_rejection_p0 = False
        
        # 로거
        self.logger: Optional[SafetyLogger] = None
    
    def set_dependencies(self, risk_analyzer: RiskAnalyzer = None,
                        ltl_checker: LTLSafetyChecker = None,
                        logger: SafetyLogger = None):
        """의존성 주입"""
        if risk_analyzer:
            self.risk_analyzer = risk_analyzer
        if ltl_checker:
            self.ltl_checker = ltl_checker
        if logger:
            self.logger = logger
    
    async def start(self):
        """중재자 시작"""
        if self.running:
            return
        
        self.running = True
        
        # 로거 초기화
        if self.logger is None:
            from .safety_logger import get_safety_logger
            self.logger = await get_safety_logger(self.config)
        
        self.task = asyncio.create_task(self._run_loop())
    
    async def stop(self):
        """중재자 정지"""
        self.running = False
        
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
    
    async def _run_loop(self):
        """5Hz 메인 루프"""
        interval = 1.0 / self.mediator_config.mediator_hz  # 0.2s
        while self.running:
            start = time.time()
            try:
                await self._mediate_cycle()
            except Exception as e:
                print(f"RiskMediator cycle error: {e}")
            
            elapsed = time.time() - start
            await asyncio.sleep(max(0, interval - elapsed))
    
    def submit_command(self, priority: int, source: str, command_type: str, 
                      params: Dict[str, Any], command_id: str = ""):
        """명령 제출 (외부 컴포넌트에서 호출)"""
        if priority not in self.command_queues:
            priority = 2  # 기본 P2
        
        cmd = {
            'id': command_id or f"{source}_{command_type}_{time.time()}",
            'source': source,
            'type': command_type,
            'params': params,
            'timestamp': time.time(),
            'priority': priority,
        }
        
        self.command_queues[priority].append(cmd)
    
    async def _mediate_cycle(self):
        """단일 중재 사이클"""
        # 1. 위험 분석 결과 가져오기
        risk_analysis = None
        if self.risk_analyzer:
            risk_analysis = self.risk_analyzer.get_latest_analysis()
        
        # 2. LTL 검증 수행 (이전 스텝 상태 기반)
        ltl_violations = []
        if self.ltl_checker:
            # TODO: 실제 VehicleState에서 SystemState 구성
            pass
        
        # 3. 명령 큐에서 대기 중인 명령 수집
        pending_commands = self._collect_pending_commands()
        
        # 4. 중재 결정 수행
        decision = self._make_decision(risk_analysis, ltl_violations, pending_commands)
        
        # 5. 결정 적용 (승인된 명령만 실행 큐에 넣기)
        self._apply_decision(decision)
        
        # 6. 로그 기록
        if self.logger:
            input_data = {
                'risk_analysis': risk_analysis.to_dict() if risk_analysis else None,
                'ltl_violations': [v.to_dict() for v in ltl_violations],
                'pending_commands': pending_commands,
            }
            await self.logger.log_mediation(
                input_data=input_data,
                decision=decision,
                latency_ms=decision.decision_time_ms,
                mission_id=getattr(self, 'mission_id', '')
            )
        
        # 통계 업데이트
        self.stats['total_cycles'] += 1
        if decision.escalation:
            self.stats['escalated'] += 1
    
    def _collect_pending_commands(self) -> List[Dict[str, Any]]:
        """모든 우선순위 큐에서 명령 수집 (우선순위 순)"""
        commands = []
        for priority in [0, 1, 2]:
            commands.extend(self.command_queues[priority])
            self.command_queues[priority].clear()
        return commands
    
    def _make_decision(self, risk_analysis: Optional[RiskAnalysis],
                       ltl_violations: List[SafetyViolation],
                       pending_commands: List[Dict[str, Any]]) -> MediationDecision:
        """중재 결정 로직"""
        start = time.time()
        
        approved = []
        rejected = []
        modified = []
        escalation = False
        
        # LTL 위반 확인
        critical_ltl = any(v.severity.value == 'CRITICAL' for v in ltl_violations)
        
        # 위험 분석 기반 기본 정책
        risk_action = risk_analysis.recommended_action if risk_analysis else None
        risk_score = risk_analysis.overall_risk_score if risk_analysis else 0
        
        for cmd in pending_commands:
            priority = cmd['priority']
            source = cmd['source']
            cmd_type = cmd['type']
            params = cmd['params']
            
            # P0 (EmergencyHandler) - 항상 승인
            if priority == 0:
                approved.append(cmd)
                continue
            
            # LTL CRITICAL 위반 시 P1/P2 모두 거부
            if critical_ltl and priority > 0:
                rejected.append(RejectedCommand(
                    source=source,
                    command_type=cmd_type,
                    reason=f"LTL critical violation: {ltl_violations[0].property_formula}",
                    priority=priority,
                ))
                self.rejected_count += 1
                self.last_rejection_p0 = True
                escalation = True
                continue
            
            # 위험도 기반 정책
            if risk_action == RecommendedAction.EMERGENCY and priority > 0:
                rejected.append(RejectedCommand(
                    source=source,
                    command_type=cmd_type,
                    reason="Risk analysis: EMERGENCY",
                    priority=priority,
                ))
                self.rejected_count += 1
                self.last_rejection_p0 = (priority == 1)
                escalation = True
                continue
            
            if risk_action == RecommendedAction.ABORT and priority > 0:
                rejected.append(RejectedCommand(
                    source=source,
                    command_type=cmd_type,
                    reason="Risk analysis: ABORT",
                    priority=priority,
                ))
                self.rejected_count += 1
                self.last_rejection_p0 = (priority == 1)
                continue
            
            # 상충 탐지 (P1 명령 간)
            if priority == 1:
                conflict_result = self._check_conflicts(cmd, pending_commands)
                if conflict_result:
                    # 수정: 파라미터 조정
                    mod = ModifiedCommand(
                        source=source,
                        command_type=cmd_type,
                        original_params=params.copy(),
                        modified_params=conflict_result['modified_params'],
                        modification_reason=f"Conflict with {conflict_result['conflict_source']}: {conflict_result['reason']}"
                    )
                    modified.append(mod)
                    # 수정된 명령으로 승인
                    approved.append({**cmd, 'params': conflict_result['modified_params']})
                    self.stats['modified'] += 1
                    continue
            
            # 기본 승인
            approved.append(cmd)
        
        # 통계
        self.stats['approved'] += len(approved)
        self.stats['rejected'] += len(rejected)
        self.stats['conflicts_detected'] += len(modified)
        
        decision = MediationDecision(
            approved_commands=approved,
            rejected_commands=rejected,
            modified_commands=modified,
            escalation=escalation,
            ltl_violations=ltl_violations,
            decision_time_ms=(time.time() - start) * 1000,
            mission_id=getattr(self, 'mission_id', '')
        )
        
        self.latest_decision = decision
        return decision
    
    def _check_conflicts(self, cmd: Dict[str, Any], 
                        all_commands: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """P1 명령 간 방향 상충 탐지 (벡터 내적)"""
        # 속도/자세 벡터 추출
        vec1 = self._extract_vector(cmd)
        if vec1 is None:
            return None
        
        for other in all_commands:
            if other is cmd or other['priority'] != 1:
                continue
            
            vec2 = self._extract_vector(other)
            if vec2 is None:
                continue
            
            # 내적 계산 (정규화)
            norm1 = np.linalg.norm(vec1)
            norm2 = np.linalg.norm(vec2)
            if norm1 == 0 or norm2 == 0:
                continue
            
            dot = np.dot(vec1, vec2) / (norm1 * norm2)
            
            # 내적 < -0.5 (120도 이상 차이) → 상충
            if dot < -0.5:
                # 수정: 첫 번째 명령 우선, 두 번째는 방향 반전 또는 축소
                modified_params = cmd['params'].copy()
                if 'velocity' in modified_params:
                    vel = np.array(modified_params['velocity'])
                    modified_params['velocity'] = (vel * 0.5).tolist()  # 50% 축소
                
                return {
                    'modified_params': modified_params,
                    'conflict_source': other['source'],
                    'reason': f"Vector conflict (dot={dot:.2f})"
                }
        
        return None
    
    def _extract_vector(self, cmd: Dict[str, Any]) -> Optional[np.ndarray]:
        """명령에서 방향 벡터 추출"""
        params = cmd.get('params', {})
        
        # 속도 벡터
        if 'velocity' in params:
            return np.array(params['velocity'], dtype=np.float64)
        
        # 자세 벡터 (roll, pitch, yaw -> 전방 벡터)
        if 'attitude' in params:
            att = np.array(params['attitude'])
            pitch, yaw = att[1], att[2]
            return np.array([
                np.cos(pitch) * np.cos(yaw),
                np.cos(pitch) * np.sin(yaw),
                -np.sin(pitch)
            ])
        
        # 웨이포인트 -> 현재 위치로부터 방향
        if 'waypoint' in params:
            wp = np.array(params['waypoint'])
            # 현재 위치는 별도 필요
            return None
        
        return None
    
    def _apply_decision(self, decision: MediationDecision):
        """결정 적용 (실제로는 실행 큐에 넣거나 콜백 호출)"""
        # 승인된 명령은 실행 계층으로 전달
        for cmd in decision.approved_commands:
            # TODO: 해당 소스 컨트롤러의 실행 큐에 넣기
            pass
        
        # 거부된 명령은 소스에 알림
        for rej in decision.rejected_commands:
            # TODO: 소스에 거부 알림
            pass
        
        # 수정된 명령은 수정된 파라미터로 실행
        for mod in decision.modified_commands:
            # TODO: 소스에 수정 알림
            pass
        
        # 에스컬레이션 시 비상 핸들러 트리거
        if decision.escalation and hasattr(self, 'emergency_handler'):
            self.emergency_handler.update_mediation_status(
                self.rejected_count, self.last_rejection_p0
            )
    
    def get_latest_decision(self) -> Optional[MediationDecision]:
        return self.latest_decision
    
    def get_stats(self) -> Dict[str, Any]:
        return self.stats.copy()


# 편의 함수
def create_risk_mediator(config_path: str = "config/safety/safety_params.yaml") -> RiskMediator:
    from .config import get_safety_config
    config = get_safety_config(config_path)
    return RiskMediator(config)