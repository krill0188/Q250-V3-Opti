"""Phase 5: 기만 엔진 + Silvus 통신 설정 모델 (Pydantic v2)"""

from typing import Dict, List, Optional, Literal
from pydantic import BaseModel, Field, field_validator
from pathlib import Path
import yaml


class ThreatPatternScores(BaseModel):
    """위협 유형별 패턴 적합도 점수"""
    RADAR: Dict[str, int] = Field(default_factory=dict)
    IR: Dict[str, int] = Field(default_factory=dict)
    OPTICAL: Dict[str, int] = Field(default_factory=dict)
    RF: Dict[str, int] = Field(default_factory=dict)
    UNKNOWN: Dict[str, int] = Field(default_factory=dict)


class DeceptionEffectiveness(BaseModel):
    """기만 효과 모델 (피격률 감소율)"""
    scores: Dict[str, float] = Field(default_factory=dict)
    default: float = 0.15


class ValidatorConfig(BaseModel):
    """기만 검증 레이어 설정"""
    enable_vo_check: bool = True
    vo_time_horizon_s: float = 3.0
    enable_hard_constraints: bool = True
    clamp_on_violation: bool = True


class LoggerConfig(BaseModel):
    """기만 로깅 설정"""
    enabled: bool = True
    path: str = "logs/deception_log.jsonl"
    max_file_mb: int = 100
    rotate_count: int = 5


class DeceptionEngineConfig(BaseModel):
    """기만 엔진 설정"""
    engine_hz: int = 5
    threat_confidence_threshold: float = 0.7
    max_deception_duration_s: float = 15.0
    threat_pattern_scores: ThreatPatternScores = Field(default_factory=ThreatPatternScores)
    deception_effectiveness: DeceptionEffectiveness = Field(default_factory=DeceptionEffectiveness)
    validator: ValidatorConfig = Field(default_factory=ValidatorConfig)
    logger: LoggerConfig = Field(default_factory=LoggerConfig)


class ChannelManagerConfig(BaseModel):
    """채널 관리자 설정"""
    max_switch_attempts: int = 3
    retry_interval_s: float = 5.0
    prefer_higher_channel: bool = False


class MessageQueueConfig(BaseModel):
    """우선순위 메시지 큐 설정"""
    max_size: int = 100
    p0_max_ratio: float = 0.5
    p1_max_ratio: float = 0.3
    p2_max_ratio: float = 0.2
    drop_policy: Literal["p2_first", "p1_then_p2", "oldest"] = "p2_first"


class SerializationConfig(BaseModel):
    """직렬화 설정"""
    format: Literal["cbor", "msgpack", "json"] = "cbor"
    compress: bool = False


class MavlinkBridgeConfig(BaseModel):
    """MAVLink 브릿지 설정"""
    custom_msg_base_id: int = 30000
    heartbeat_hz: int = 1
    link_status_hz: int = 1


class SilvusConfig(BaseModel):
    """Silvus 통신 설정"""
    monitor_hz: int = 10
    per_threshold_pct: float = 10.0
    rssi_threshold_dbm: float = -85.0
    snr_threshold_db: float = 5.0
    jitter_threshold_ms: float = 50.0
    channel_scan_list: List[int] = Field(default_factory=lambda: [1, 6, 11, 14, 19])
    scan_duration_s: float = 2.0
    channel_manager: ChannelManagerConfig = Field(default_factory=ChannelManagerConfig)
    message_queue: MessageQueueConfig = Field(default_factory=MessageQueueConfig)
    serialization: SerializationConfig = Field(default_factory=SerializationConfig)
    mavlink: MavlinkBridgeConfig = Field(default_factory=MavlinkBridgeConfig)


class SafetyGateConfig(BaseModel):
    """안전 게이트 연동 설정 (Phase 6 준비)"""
    enabled: bool = False
    p0_timeout_ms: int = 100
    escalation_threshold: int = 3


class DeterminismConfig(BaseModel):
    """결정론성 설정"""
    fixed_seed: bool = True
    mission_seed_base: int = 0xDECE1710


class DeceptionConfig(BaseModel):
    """Phase 5 전체 설정"""
    deception: DeceptionEngineConfig = Field(default_factory=DeceptionEngineConfig)
    silvus: SilvusConfig = Field(default_factory=SilvusConfig)
    safety_gate: SafetyGateConfig = Field(default_factory=SafetyGateConfig)
    determinism: DeterminismConfig = Field(default_factory=DeterminismConfig)

    @classmethod
    def from_yaml(cls, path: str) -> "DeceptionConfig":
        """YAML 파일에서 설정 로드"""
        with open(path, 'r') as f:
            data = yaml.safe_load(f)
        return cls(**data)

    def to_yaml(self, path: str):
        """YAML 파일로 저장"""
        data = self.model_dump()
        with open(path, 'w') as f:
            yaml.dump(data, f, default_flow_style=False, sort_keys=False)


# 전역 설정 인스턴스 (지연 로딩)
_config: Optional[DeceptionConfig] = None


def get_deception_config(path: str = "config/deception/deception_params.yaml") -> DeceptionConfig:
    """전역 설정 인스턴스 반환 (싱글톤)"""
    global _config
    if _config is None:
        _config = DeceptionConfig.from_yaml(path)
    return _config


def reset_deception_config():
    """설정 리셋 (테스트용)"""
    global _config
    _config = None