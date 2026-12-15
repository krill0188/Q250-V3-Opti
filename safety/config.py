"""Phase 6: 안전 게이트 설정 모델 (Pydantic v2)"""

from typing import Dict, List, Optional, Literal
from pydantic import BaseModel, Field
import yaml
import os


class LLMSettings(BaseModel):
    """LLM 공급자 설정"""
    provider: str = "openrouter"
    model: str = "nvidia/nemotron-3-ultra-550b-a55b"
    base_url: str = "https://openrouter.ai/api/v1"
    api_key_env: str = "OPENROUTER_API_KEY"
    temperature: float = 0.0
    top_p: float = 1.0
    max_tokens: int = 2048
    function_calling: bool = True
    strict_schema: bool = True
    
    def get_api_key(self) -> str:
        """환경변수에서 API 키 조회"""
        key = os.getenv(self.api_key_env)
        if not key:
            raise ValueError(f"Environment variable {self.api_key_env} not set")
        return key


class EmergencyThresholds(BaseModel):
    """비상 트리거 임계값"""
    link_per_threshold: int = 90
    link_duration_threshold_s: float = 5.0
    link_no_ack_threshold: int = 10
    battery_pct_threshold: int = 15
    battery_voltage_threshold_v: float = 3.3
    ttc_threshold_s: float = 2.0
    descent_rate_threshold_mps: float = 10.0
    llm_timeout_count_threshold: int = 3
    mediation_rejected_threshold: int = 2


class AbstractionSettings(BaseModel):
    """LTL 상태 추상화 버킷"""
    altitude_bucket_m: float = 10.0
    speed_bucket_mps: float = 5.0
    angle_bucket_deg: float = 5.0
    time_bucket_s: float = 0.1


class LoggingSettings(BaseModel):
    """로깅 설정"""
    path: str = "logs/safety_gate.jsonl"
    max_file_mb: int = 100
    rotate_count: int = 5
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"


class DeterminismSettings(BaseModel):
    """결정론성 설정"""
    risk_analyzer_seed_base: int = 0xA1B2C3D4
    mediator_seed_base: int = 0xD4C3B2A1
    mission_seed_offset: bool = True


class SafetyGateConfig(BaseModel):
    """안전 게이트 전체 설정"""
    risk_analyzer_hz: int = 2
    mediator_hz: int = 5
    ltl_horizon: int = 50
    llm_timeout_ms: int = 200
    llm_max_retries: int = 2
    fallback_threshold: int = 3
    
    emergency: EmergencyThresholds = Field(default_factory=EmergencyThresholds)
    ltl_properties: List[str] = Field(default_factory=lambda: [
        "G(!collision)",
        "G(pullup_triggered -> F pullup_complete)",
        "G(link_lost -> F(link_restored | emergency_land))",
        "G(battery_critical -> F emergency_land)",
        "G(deception_active -> (speed <= max_speed && angle <= max_angle))",
    ])
    abstraction: AbstractionSettings = Field(default_factory=AbstractionSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    determinism: DeterminismSettings = Field(default_factory=DeterminismSettings)
    llm: LLMSettings = Field(default_factory=LLMSettings)
    
    @classmethod
    def from_yaml(cls, path: str) -> "SafetyGateConfig":
        """YAML 파일에서 설정 로드"""
        with open(path, 'r') as f:
            data = yaml.safe_load(f)
        # safety_gate 키 아래에 있는 경우 처리
        if 'safety_gate' in data:
            data = data['safety_gate']
        if 'llm' in data:
            data['llm'] = data['llm']
        return cls(**data)
    
    def to_yaml(self, path: str):
        """YAML 파일로 저장"""
        data = self.model_dump()
        with open(path, 'w') as f:
            yaml.dump(data, f, default_flow_style=False, sort_keys=False)


# 전역 설정 인스턴스 (지연 로딩)
_config: Optional[SafetyGateConfig] = None


def get_safety_config(path: str = "config/safety/safety_params.yaml") -> SafetyGateConfig:
    """전역 설정 인스턴스 반환 (싱글톤)"""
    global _config
    if _config is None:
        _config = SafetyGateConfig.from_yaml(path)
    return _config


def reset_safety_config():
    """설정 리셋 (테스트용)"""
    global _config
    _config = None