"""다이브 어택 설정 모델 (Pydantic v2)"""

from typing import List, Dict, Optional, Literal
from pydantic import BaseModel, Field, field_validator
from pathlib import Path
import yaml


class LUTQuantization(BaseModel):
    alt_m: float = 10.0
    angle_deg: float = 5.0
    speed_mps: float = 5.0
    pullup_m: float = 10.0


class LUTConfig(BaseModel):
    max_entries: int = 1000
    quantization: LUTQuantization = Field(default_factory=LUTQuantization)
    persistence_path: str = "config/dive/lut_cache.json"


class MPConfig(BaseModel):
    horizon_steps: int = 20
    dt: float = 0.05
    state_weights: List[float] = Field(default_factory=lambda: [10.0, 10.0, 100.0, 1.0, 1.0, 1.0, 0.1, 0.1, 0.1])
    control_weights: List[float] = Field(default_factory=lambda: [0.1, 0.1, 0.1, 0.1])


class PatternParams(BaseModel):
    # SPIRAL_DIVE
    spiral_radius_m: float = 100.0
    spiral_turn_rate_dps: float = 20.0
    spiral_descent_rate_mps: float = 10.0
    # SINE_DIVE
    sine_amplitude_deg: float = 20.0
    sine_frequency_hz: float = 0.5
    sine_descent_rate_mps: float = 10.0
    # RANDOM_JINK
    jink_max_angle_change_deg: float = 30.0
    jink_min_segment_s: float = 1.0
    jink_descent_rate_mps: float = 10.0
    # FAKE_CRASH
    fake_crash_dive_angle_deg: float = 80.0
    fake_crash_duration_s: float = 3.0
    fake_crash_pullup_alt_m: float = 40.0
    # MULTI_PULSE
    multi_pulse_count: int = 4
    multi_pulse_interval_s: float = 2.0
    multi_pulse_sequence: List[str] = Field(default_factory=lambda: ["spiral_dive", "sine_dive", "random_jink"])


class TriggerThresholds(BaseModel):
    lidar_distance_m: float = 50.0
    lidar_vertical_speed_mps: float = -5.0
    terrain_clearance_m: float = 30.0
    time_trigger_s: float = 20.0


class DiveConfig(BaseModel):
    # 하드 제약 (안전 게이트 P0)
    max_dive_speed_mps: float = 80.0
    max_dive_angle_deg: float = 80.0
    min_pullup_alt_m: float = 30.0
    max_dive_duration_s: float = 20.0
    
    # 풀업 기동
    max_pullup_pitch_rate_dps: float = 30.0
    pullup_thrust_factor: float = 1.2
    
    # 서브 설정
    mpc: MPConfig = Field(default_factory=MPConfig)
    lut: LUTConfig = Field(default_factory=LUTConfig)
    patterns: PatternParams = Field(default_factory=PatternParams)
    triggers: TriggerThresholds = Field(default_factory=TriggerThresholds)
    
    @field_validator('max_dive_speed_mps', 'max_dive_angle_deg', 'min_pullup_alt_m')
    @classmethod
    def validate_positive(cls, v):
        if v <= 0:
            raise ValueError("Must be positive")
        return v
    
    @classmethod
    def from_yaml(cls, path: str) -> "DiveConfig":
        """YAML 파일에서 설정 로드"""
        with open(path, 'r') as f:
            data = yaml.safe_load(f)
        return cls(**data.get('dive', {}))
    
    def to_yaml(self, path: str):
        """YAML 파일로 저장"""
        data = {'dive': self.model_dump()}
        with open(path, 'w') as f:
            yaml.dump(data, f, default_flow_style=False, sort_keys=False)


# 전역 설정 인스턴스 (지연 로딩)
_config: Optional[DiveConfig] = None


def get_dive_config(path: str = "config/dive/dive_params.yaml") -> DiveConfig:
    """전역 설정 인스턴스 반환 (싱글톤)"""
    global _config
    if _config is None:
        _config = DiveConfig.from_yaml(path)
    return _config


def reset_dive_config():
    """설정 리셋 (테스트용)"""
    global _config
    _config = None