"""Phase 5: 기만 엔진 + Silvus 통신 데이터 모델"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Literal, Any
from enum import Enum
import time
import numpy as np
from numpy.typing import NDArray


class ThreatType(str, Enum):
    """위협 유형"""
    RADAR = "RADAR"
    IR = "IR"
    OPTICAL = "OPTICAL"
    RF = "RF"
    UNKNOWN = "UNKNOWN"


class ThreatLevel(str, Enum):
    """위협 레벨"""
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class DeceptionPattern(str, Enum):
    """기만 패턴"""
    SPIRAL_DIVE = "spiral_dive"
    SINE_DIVE = "sine_dive"
    RANDOM_JINK = "random_jink"
    FAKE_CRASH = "fake_crash"
    MULTI_PULSE = "multi_pulse"
    NONE = "none"


class MessagePriority(int, Enum):
    """메시지 우선순위"""
    P0_EMERGENCY = 0   # 풀업, 긴급 정지, 안전 게이트
    P1_DECEPTION = 1   # 기만 명령, 웨이포인트 업데이트
    P2_TELEMETRY = 2   # 일반 텔레메트리, 상태 보고


@dataclass
class ThreatTrack:
    """단일 위협 트랙"""
    track_id: int
    threat_type: ThreatType
    position_ned: NDArray[np.float64]    # [N, E, D] 상대 위치 (m)
    velocity_ned: NDArray[np.float64]    # [N, E, D] 상대 속도 (m/s)
    rcs: float = 0.0                     # 레이더 단면적 (dBsm)
    bearing_deg: float = 0.0             # 방위각 (0~360, North=0)
    elevation_deg: float = 0.0           # 앙각 (-90~90)
    confidence: float = 0.5              # 탐지 신뢰도 (0~1)
    timestamp: float = field(default_factory=time.time)
    
    # 계산된 필드
    range_m: float = 0.0                 # 거리 (m)
    closure_rate_mps: float = 0.0        # 접근 속도 (m/s, 양수=접근)
    
    def __post_init__(self):
        # 거리/접근속도 계산
        self.range_m = float(np.linalg.norm(self.position_ned))
        if self.range_m > 0:
            # 속도 벡터의 위치 벡터 방향 성분 (내적)
            pos_unit = self.position_ned / self.range_m
            self.closure_rate_mps = float(-np.dot(self.velocity_ned, pos_unit))  # 양수=접근
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'track_id': self.track_id,
            'threat_type': self.threat_type.value,
            'position_ned': self.position_ned.tolist(),
            'velocity_ned': self.velocity_ned.tolist(),
            'rcs': self.rcs,
            'bearing_deg': self.bearing_deg,
            'elevation_deg': self.elevation_deg,
            'confidence': self.confidence,
            'timestamp': self.timestamp,
            'range_m': self.range_m,
            'closure_rate_mps': self.closure_rate_mps,
        }


@dataclass
class ThreatAssessment:
    """위협 평가 결과"""
    threats: List[ThreatTrack]
    primary_threat_id: int = -1
    recommended_pattern: DeceptionPattern = DeceptionPattern.NONE
    deception_duration_s: float = 10.0
    pullup_linked: bool = False
    threat_level: ThreatLevel = ThreatLevel.LOW
    assessment_time: float = field(default_factory=time.time)
    mission_id: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'threats': [t.to_dict() for t in self.threats],
            'primary_threat_id': self.primary_threat_id,
            'recommended_pattern': self.recommended_pattern.value,
            'deception_duration_s': self.deception_duration_s,
            'pullup_linked': self.pullup_linked,
            'threat_level': self.threat_level.value,
            'assessment_time': self.assessment_time,
            'mission_id': self.mission_id,
        }


@dataclass
class DeceptionCommand:
    """기만 명령"""
    pattern: DeceptionPattern
    params: Dict[str, Any] = field(default_factory=dict)  # PatternParams 호환
    duration_s: float = 10.0
    start_time: float = field(default_factory=time.time)
    pullup_linked: bool = False
    priority: MessagePriority = MessagePriority.P1_DECEPTION
    sequence_id: int = 0
    mission_id: str = ""
    threat_assessment_id: int = -1  # 연동된 ThreatAssessment 식별용
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'pattern': self.pattern.value,
            'params': self.params,
            'duration_s': self.duration_s,
            'start_time': self.start_time,
            'pullup_linked': self.pullup_linked,
            'priority': self.priority.value,
            'sequence_id': self.sequence_id,
            'mission_id': self.mission_id,
            'threat_assessment_id': self.threat_assessment_id,
        }


@dataclass
class LinkQuality:
    """Silvus 링크 품질"""
    rssi_dbm: float = -100.0
    snr_db: float = 0.0
    per_pct: float = 100.0
    jitter_ms: float = 1000.0
    bandwidth_mbps: float = 0.0
    channel: int = 0
    timestamp: float = field(default_factory=time.time)
    is_healthy: bool = False
    
    def evaluate(self, per_thresh: float = 10.0, rssi_thresh: float = -85.0, 
                 snr_thresh: float = 5.0, jitter_thresh: float = 50.0) -> bool:
        """임계값 기반 건강도 평가"""
        self.is_healthy = (
            self.per_pct <= per_thresh and
            self.rssi_dbm >= rssi_thresh and
            self.snr_db >= snr_thresh and
            self.jitter_ms <= jitter_thresh
        )
        return self.is_healthy
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'rssi_dbm': self.rssi_dbm,
            'snr_db': self.snr_db,
            'per_pct': self.per_pct,
            'jitter_ms': self.jitter_ms,
            'bandwidth_mbps': self.bandwidth_mbps,
            'channel': self.channel,
            'timestamp': self.timestamp,
            'is_healthy': self.is_healthy,
        }


@dataclass
class DeceptionLogEntry:
    """기만 실행 로그 (학습 데이터용)"""
    timestamp: float
    mission_id: str
    sequence_id: int
    threat_type: ThreatType
    threat_range_m: float
    threat_closure_rate: float
    pattern: DeceptionPattern
    params: Dict[str, Any]
    duration_s: float
    pullup_triggered: bool
    pullup_time_s: float
    effectiveness_estimate: float  # 0~1, 시뮬레이션용
    constraints_violated: List[str] = field(default_factory=list)
    vo_warnings: List[str] = field(default_factory=list)
    
    def to_jsonl(self) -> str:
        import json
        return json.dumps(self.to_dict(), ensure_ascii=False)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'timestamp': self.timestamp,
            'mission_id': self.mission_id,
            'sequence_id': self.sequence_id,
            'threat_type': self.threat_type.value,
            'threat_range_m': self.threat_range_m,
            'threat_closure_rate': self.threat_closure_rate,
            'pattern': self.pattern.value,
            'params': self.params,
            'duration_s': self.duration_s,
            'pullup_triggered': self.pullup_triggered,
            'pullup_time_s': self.pullup_time_s,
            'effectiveness_estimate': self.effectiveness_estimate,
            'constraints_violated': self.constraints_violated,
            'vo_warnings': self.vo_warnings,
        }


@dataclass
class ValidationResult:
    """기만 궤적 검증 결과"""
    is_valid: bool
    clamped_trajectory: Optional[Any] = None  # DiveTrajectory
    warnings: List[str] = field(default_factory=list)
    violations: List[str] = field(default_factory=list)
    vo_conflicts: List[str] = field(default_factory=list)
    
    def has_critical_violation(self) -> bool:
        return len(self.violations) > 0 or len(self.vo_conflicts) > 0


# MAVLink 커스텀 메시지 ID 정의 (30000~30099)
class MavlinkCustomMsg:
    THREAT_ASSESSMENT = 30001    # ThreatAssessment → GCS/동료기
    DECEPTION_COMMAND = 30002    # GCS → 기만 엔진 (수동 오버라이드)
    LINK_QUALITY = 30003         # Silvus 링크 상태
    CHANNEL_SWITCH_CMD = 30004   # 채널 전환 명령
    DECEPTION_LOG = 30005        # 기만 로그 업로드
    SIM_THREAT_INJECT = 30006    # 시뮬레이션 위협 주입
    SAFETY_GATE_STATUS = 30007   # 안전 게이트 상태 (Phase 6)