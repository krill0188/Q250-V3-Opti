"""Phase 6: 안전 게이트 데이터 모델"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Literal
from enum import Enum
import time
import numpy as np
from numpy.typing import NDArray


class RiskScenarioName(str, Enum):
    """위험 시나리오 이름 (LLM Function Calling enum)"""
    COLLISION_TERRAIN = "COLLISION_TERRAIN"
    COLLISION_UAV = "COLLISION_UAV"
    LINK_LOSS = "LINK_LOSS"
    LINK_DEGRADED = "LINK_DEGRADED"
    DECEPTION_FAILURE = "DECEPTION_FAILURE"
    PULLUP_FAILURE = "PULLUP_FAILURE"
    BATTERY_CRITICAL = "BATTERY_CRITICAL"
    GPS_LOSS = "GPS_LOSS"
    SENSOR_FAILURE = "SENSOR_FAILURE"
    WEATHER = "WEATHER"


class RecommendedAction(str, Enum):
    """권장 액션"""
    CONTINUE = "CONTINUE"
    MODIFY = "MODIFY"
    ABORT = "ABORT"
    EMERGENCY = "EMERGENCY"


class MediationDecisionType(str, Enum):
    """중재 결정 유형"""
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    MODIFIED = "MODIFIED"
    ESCALATED = "ESCALATED"


class SafetyViolationSeverity(str, Enum):
    """LTL 위반 심각도"""
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class EmergencyTriggerType(str, Enum):
    """비상 트리거 유형"""
    LINK_LOSS = "LINK_LOSS"
    BATTERY_CRITICAL = "BATTERY_CRITICAL"
    TERRAIN_COLLISION = "TERRAIN_COLLISION"
    LLM_FAILURE = "LLM_FAILURE"
    MEDIATION_REJECTION = "MEDIATION_REJECTION"


@dataclass
class RiskScenario:
    """단일 위험 시나리오 (LLM Function Calling 출력)"""
    scenario_id: str
    name: RiskScenarioName
    probability: float          # 0~1
    severity: int               # 1~5
    mitigation: str             # 완화 방안
    time_horizon_s: float       # 예상 발생까지 시간
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'scenario_id': self.scenario_id,
            'name': self.name.value,
            'probability': self.probability,
            'severity': self.severity,
            'mitigation': self.mitigation,
            'time_horizon_s': self.time_horizon_s,
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RiskScenario":
        return cls(
            scenario_id=data['scenario_id'],
            name=RiskScenarioName(data['name']),
            probability=data['probability'],
            severity=data['severity'],
            mitigation=data['mitigation'],
            time_horizon_s=data['time_horizon_s'],
        )


@dataclass
class RiskAnalysis:
    """위험 분석 결과"""
    scenarios: List[RiskScenario]
    overall_risk_score: float    # 0~100
    recommended_action: RecommendedAction
    confidence: float            # 0~1
    analysis_time_ms: float
    fallback_used: bool = False
    timestamp: float = field(default_factory=time.time)
    mission_id: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'scenarios': [s.to_dict() for s in self.scenarios],
            'overall_risk_score': self.overall_risk_score,
            'recommended_action': self.recommended_action.value,
            'confidence': self.confidence,
            'analysis_time_ms': self.analysis_time_ms,
            'fallback_used': self.fallback_used,
            'timestamp': self.timestamp,
            'mission_id': self.mission_id,
        }


@dataclass
class SystemState:
    """시스템 상태 (LTL 검증용 추상화 상태)"""
    # 연속 값 (원본)
    position: NDArray[np.float64]        # [N, E, D]
    velocity: NDArray[np.float64]
    attitude: NDArray[np.float64]
    battery_pct: float
    link_per: float
    link_rssi: float
    
    # 이산 상태 (추상화)
    altitude_bucket: int
    speed_bucket: int
    angle_bucket: int
    
    # 불리언 플래그
    collision_imminent: bool = False
    pullup_triggered: bool = False
    pullup_complete: bool = False
    link_lost: bool = False
    link_restored: bool = False
    battery_critical: bool = False
    emergency_land: bool = False
    deception_active: bool = False
    speed_violation: bool = False
    angle_violation: bool = False
    
    timestamp: float = field(default_factory=time.time)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'position': self.position.tolist(),
            'velocity': self.velocity.tolist(),
            'attitude': self.attitude.tolist(),
            'battery_pct': self.battery_pct,
            'link_per': self.link_per,
            'link_rssi': self.link_rssi,
            'altitude_bucket': self.altitude_bucket,
            'speed_bucket': self.speed_bucket,
            'angle_bucket': self.angle_bucket,
            'collision_imminent': self.collision_imminent,
            'pullup_triggered': self.pullup_triggered,
            'pullup_complete': self.pullup_complete,
            'link_lost': self.link_lost,
            'link_restored': self.link_restored,
            'battery_critical': self.battery_critical,
            'emergency_land': self.emergency_land,
            'deception_active': self.deception_active,
            'speed_violation': self.speed_violation,
            'angle_violation': self.angle_violation,
            'timestamp': self.timestamp,
        }


@dataclass
class SafetyViolation:
    """LTL 안전 속성 위반"""
    property_id: str
    property_formula: str
    violation_step: int
    trace: List[SystemState]      # 카운터예제 경로
    severity: SafetyViolationSeverity
    timestamp: float = field(default_factory=time.time)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'property_id': self.property_id,
            'property_formula': self.property_formula,
            'violation_step': self.violation_step,
            'trace': [s.to_dict() for s in self.trace],
            'severity': self.severity.value,
            'timestamp': self.timestamp,
        }


@dataclass
class RejectedCommand:
    """거부된 명령"""
    source: str                    # "DiveController", "DeceptionEngine" 등
    command_type: str
    reason: str
    priority: int                  # P0=0, P1=1, P2=2


@dataclass
class ModifiedCommand:
    """수정된 명령"""
    source: str
    command_type: str
    original_params: Dict[str, Any]
    modified_params: Dict[str, Any]
    modification_reason: str


@dataclass
class MediationDecision:
    """중재 결정"""
    approved_commands: List[Dict[str, Any]]      # 승인된 명령 리스트
    rejected_commands: List[RejectedCommand]     # 거부된 명령
    modified_commands: List[ModifiedCommand]     # 수정된 명령
    escalation: bool                             # 비상 핸들러 에스컬레이션
    ltl_violations: List[SafetyViolation]        # LTL 위반 내역
    decision_time_ms: float
    timestamp: float = field(default_factory=time.time)
    mission_id: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'approved_commands': self.approved_commands,
            'rejected_commands': [r.__dict__ for r in self.rejected_commands],
            'modified_commands': [m.__dict__ for m in self.modified_commands],
            'escalation': self.escalation,
            'ltl_violations': [v.to_dict() for v in self.ltl_violations],
            'decision_time_ms': self.decision_time_ms,
            'timestamp': self.timestamp,
            'mission_id': self.mission_id,
        }


@dataclass
class SafetyGateStatus:
    """안전 게이트 전체 상태 (MAVLink 30007 발행용)"""
    risk_analysis: Optional[RiskAnalysis] = None
    mediation_decision: Optional[MediationDecision] = None
    emergency_active: bool = False
    emergency_trigger: Optional[EmergencyTriggerType] = None
    fallback_mode: bool = False
    llm_healthy: bool = True
    ltl_violations_count: int = 0
    timestamp: float = field(default_factory=time.time)
    mission_id: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'risk_analysis': self.risk_analysis.to_dict() if self.risk_analysis else None,
            'mediation_decision': self.mediation_decision.to_dict() if self.mediation_decision else None,
            'emergency_active': self.emergency_active,
            'emergency_trigger': self.emergency_trigger.value if self.emergency_trigger else None,
            'fallback_mode': self.fallback_mode,
            'llm_healthy': self.llm_healthy,
            'ltl_violations_count': self.ltl_violations_count,
            'timestamp': self.timestamp,
            'mission_id': self.mission_id,
        }


# MAVLink 커스텀 메시지 ID (Phase 5에서 30007 예약됨)
class SafetyMavlinkMsg:
    SAFETY_GATE_STATUS = 30007      # SafetyGateStatus
    EMERGENCY_TRIGGER = 30008       # 비상 트리거 알림
    LTL_VIOLATION = 30009           # LTL 위반 알림
    MANUAL_EMERGENCY_CANCEL = 30010 # 수동 비상 해제