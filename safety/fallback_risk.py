"""Phase 6: 룰 기반 폴백 위험 모델 (CL-03, LLM 실패 시)"""

import numpy as np
from numpy.typing import NDArray
from typing import Dict, List, Optional, Any
from dataclasses import dataclass

from .config import get_safety_config, SafetyGateConfig
from .models import RiskScenario, RiskAnalysis, RiskScenarioName, RecommendedAction


@dataclass
class FallbackRiskInput:
    """폴백 모델 입력 데이터"""
    # VehicleState에서 추출
    position: NDArray[np.float64]        # [N, E, D]
    velocity: NDArray[np.float64]
    battery_pct: float
    
    # APF+VO 상태
    apf_vo_status: str                   # "SAFE", "CAUTION", "CRITICAL"
    
    # 링크 품질
    link_per: float
    link_rssi: float
    link_duration_s: float               # 저하 지속 시간
    link_no_ack_count: int               # ACK 미수신 횟수
    
    # 기만 상태
    deception_active: bool
    validator_violations: List[str]      # 검증 위반 내역
    
    # FSM 상태
    fsm_state: str                       # "IDLE", "DIVE_ENTRY", "DIVE_EXECUTE", "PULLUP", "RECOVERY", "EMERGENCY"
    pullup_alt_m: float                  # 현재 풀업 고도
    
    # GPS/센서
    gps_healthy: bool
    
    # LLM 상태
    llm_timeout_count: int
    fallback_active: bool
    
    # 미션
    mission_id: str = ""


class FallbackRiskModel:
    """
    결정론적 룰 기반 위험 모델 (LLM 폴백용)
    
    특징:
    - 완전 결정론적 (난수 미사용, 시드 불필요)
    - 휴리스틱 가중합으로 종합 위험도 계산
    - LLM RiskAnalysis와 동일한 출력 인터페이스
    - 임계값 기반 트리거 (CL-03)
    """
    
    # 시나리오별 가중치 (종합 점수 계산용)
    SCENARIO_WEIGHTS = {
        RiskScenarioName.COLLISION_TERRAIN: 1.0,
        RiskScenarioName.COLLISION_UAV: 1.0,
        RiskScenarioName.LINK_LOSS: 1.5,      # 링크 두절은 치명적
        RiskScenarioName.LINK_DEGRADED: 0.5,
        RiskScenarioName.DECEPTION_FAILURE: 0.8,
        RiskScenarioName.PULLUP_FAILURE: 1.5,  # 풀업 실패는 치명적
        RiskScenarioName.BATTERY_CRITICAL: 1.5,
        RiskScenarioName.GPS_LOSS: 0.3,
        RiskScenarioName.SENSOR_FAILURE: 0.4,
        RiskScenarioName.WEATHER: 0.2,
    }
    
    # 심각도 기본값 (시나리오 타입별)
    DEFAULT_SEVERITY = {
        RiskScenarioName.COLLISION_TERRAIN: 5,
        RiskScenarioName.COLLISION_UAV: 4,
        RiskScenarioName.LINK_LOSS: 5,
        RiskScenarioName.LINK_DEGRADED: 3,
        RiskScenarioName.DECEPTION_FAILURE: 4,
        RiskScenarioName.PULLUP_FAILURE: 5,
        RiskScenarioName.BATTERY_CRITICAL: 5,
        RiskScenarioName.GPS_LOSS: 2,
        RiskScenarioName.SENSOR_FAILURE: 3,
        RiskScenarioName.WEATHER: 2,
    }
    
    def __init__(self, config: SafetyGateConfig = None):
        self.config = config or get_safety_config()
        self.emergency = self.config.emergency
        self.weights = self.SCENARIO_WEIGHTS
        self.default_severity = self.DEFAULT_SEVERITY
        
        # 통계
        self.stats = {
            'total_calls': 0,
            'fallback_activations': 0,
            'scenario_counts': {s.name: 0 for s in RiskScenarioName},
        }
    
    def analyze(self, input_data: FallbackRiskInput) -> RiskAnalysis:
        """입력 데이터 → 위험 분석 결과 (결정론적)"""
        self.stats['total_calls'] += 1
        self.stats['fallback_activations'] += 1
        
        scenarios = []
        scenario_id = 0
        
        # 1. 지형 충돌 위험
        prob = self._collision_terrain_prob(input_data)
        if prob > 0.01:
            scenarios.append(RiskScenario(
                scenario_id=f"fallback_terrain_{scenario_id}",
                name=RiskScenarioName.COLLISION_TERRAIN,
                probability=prob,
                severity=self.default_severity[RiskScenarioName.COLLISION_TERRAIN],
                mitigation="즉시 풀업 실행, 지형 회피 기동",
                time_horizon_s=abs(input_data.position[2]) / max(0.1, abs(input_data.velocity[2])) if input_data.velocity[2] < 0 else 30.0
            ))
            scenario_id += 1
            self.stats['scenario_counts'][RiskScenarioName.COLLISION_TERRAIN.name] += 1
        
        # 2. 타 UAV/장애물 충돌 위험
        prob = self._collision_uav_prob(input_data)
        if prob > 0.01:
            scenarios.append(RiskScenario(
                scenario_id=f"fallback_uav_{scenario_id}",
                name=RiskScenarioName.COLLISION_UAV,
                probability=prob,
                severity=self.default_severity[RiskScenarioName.COLLISION_UAV],
                mitigation="APF+VO 회피 속도 적용, 기만 패턴 중단",
                time_horizon_s=3.0
            ))
            scenario_id += 1
            self.stats['scenario_counts'][RiskScenarioName.COLLISION_UAV.name] += 1
        
        # 3. 링크 완전 두절
        prob = self._link_loss_prob(input_data)
        if prob > 0.01:
            scenarios.append(RiskScenario(
                scenario_id=f"fallback_link_loss_{scenario_id}",
                name=RiskScenarioName.LINK_LOSS,
                probability=prob,
                severity=self.default_severity[RiskScenarioName.LINK_LOSS],
                mitigation="비상 비콘 전송, RTL 모드 전환",
                time_horizon_s=max(0, self.emergency.link_duration_threshold_s - input_data.link_duration_s)
            ))
            scenario_id += 1
            self.stats['scenario_counts'][RiskScenarioName.LINK_LOSS.name] += 1
        
        # 4. 링크 열화
        prob = self._link_degraded_prob(input_data)
        if prob > 0.01:
            scenarios.append(RiskScenario(
                scenario_id=f"fallback_link_degraded_{scenario_id}",
                name=RiskScenarioName.LINK_DEGRADED,
                probability=prob,
                severity=self.default_severity[RiskScenarioName.LINK_DEGRADED],
                mitigation="채널 자동 전환, 메시지 우선순위 P0 보호",
                time_horizon_s=10.0
            ))
            scenario_id += 1
            self.stats['scenario_counts'][RiskScenarioName.LINK_DEGRADED.name] += 1
        
        # 5. 기만 실패
        prob = self._deception_failure_prob(input_data)
        if prob > 0.01:
            scenarios.append(RiskScenario(
                scenario_id=f"fallback_deception_{scenario_id}",
                name=RiskScenarioName.DECEPTION_FAILURE,
                probability=prob,
                severity=self.default_severity[RiskScenarioName.DECEPTION_FAILURE],
                mitigation="기만 즉시 중단, 기본 다이브 궤적 복원",
                time_horizon_s=5.0
            ))
            scenario_id += 1
            self.stats['scenario_counts'][RiskScenarioName.DECEPTION_FAILURE.name] += 1
        
        # 6. 풀업 실패
        prob = self._pullup_failure_prob(input_data)
        if prob > 0.01:
            scenarios.append(RiskScenario(
                scenario_id=f"fallback_pullup_{scenario_id}",
                name=RiskScenarioName.PULLUP_FAILURE,
                probability=prob,
                severity=self.default_severity[RiskScenarioName.PULLUP_FAILURE],
                mitigation="최대 피치 레이트 풀업, 비상 전력 투입",
                time_horizon_s=input_data.pullup_alt_m / max(0.1, abs(input_data.velocity[2]))
            ))
            scenario_id += 1
            self.stats['scenario_counts'][RiskScenarioName.PULLUP_FAILURE.name] += 1
        
        # 7. 배터리 임계
        prob = self._battery_critical_prob(input_data)
        if prob > 0.01:
            scenarios.append(RiskScenario(
                scenario_id=f"fallback_battery_{scenario_id}",
                name=RiskScenarioName.BATTERY_CRITICAL,
                probability=prob,
                severity=self.default_severity[RiskScenarioName.BATTERY_CRITICAL],
                mitigation="즉시 비상 착륙, 최소 전력 모드",
                time_horizon_s=60.0 * input_data.battery_pct / 100.0
            ))
            scenario_id += 1
            self.stats['scenario_counts'][RiskScenarioName.BATTERY_CRITICAL.name] += 1
        
        # 8. GPS 상실 (보조적)
        prob = self._gps_loss_prob(input_data)
        if prob > 0.01:
            scenarios.append(RiskScenario(
                scenario_id=f"fallback_gps_{scenario_id}",
                name=RiskScenarioName.GPS_LOSS,
                probability=prob,
                severity=self.default_severity[RiskScenarioName.GPS_LOSS],
                mitigation="Non-GPS 모드 전환 (VIO/Optical Flow/EKF2)",
                time_horizon_s=30.0
            ))
            scenario_id += 1
            self.stats['scenario_counts'][RiskScenarioName.GPS_LOSS.name] += 1
        
        # 종합 위험도 계산 (가중합)
        overall_score = self._compute_overall_score(scenarios)
        
        # 권장 액션 결정
        recommended = self._decide_action(overall_score, scenarios, input_data)
        
        return RiskAnalysis(
            scenarios=scenarios,
            overall_risk_score=overall_score,
            recommended_action=recommended,
            confidence=0.7,  # 폴백은 신뢰도 낮음
            analysis_time_ms=1.0,  # 거의 즉석 계산
            fallback_used=True,
            mission_id=input_data.mission_id
        )
    
    def _collision_terrain_prob(self, inp: FallbackRiskInput) -> float:
        """지형 충돌 확률: 고도 기반 + 하강 속도"""
        alt = abs(inp.position[2])  # 고도 (m, 양수)
        v_down = inp.velocity[2]    # 하강 속도 (음수=하강)
        
        if v_down >= 0:  # 상승 중이면 위험 낮음
            return 0.0
        
        # 고도 30m 미만 + 하강 시 위험 급증
        alt_factor = max(0.0, 1.0 - alt / 30.0)  # 30m에서 0, 0m에서 1
        speed_factor = min(1.0, abs(v_down) / 20.0)  # 20m/s에서 1
        
        return min(1.0, alt_factor * 0.7 + speed_factor * 0.3)
    
    def _collision_uav_prob(self, inp: FallbackRiskInput) -> float:
        """타 UAV 충돌 확률: APF+VO 상태 기반"""
        status_map = {
            "SAFE": 0.02,
            "CAUTION": 0.35,
            "CRITICAL": 0.85,
        }
        return status_map.get(inp.apf_vo_status, 0.05)
    
    def _link_loss_prob(self, inp: FallbackRiskInput) -> float:
        """링크 완전 두절 확률: PER + 지속시간 + ACK 실패"""
        if inp.link_per < self.emergency.link_per_threshold:
            return 0.0
        
        # PER 90% 이상 + 5초 지속 + ACK 10회 실패
        per_factor = (inp.link_per - self.emergency.link_per_threshold) / (100 - self.emergency.link_per_threshold)
        duration_factor = min(1.0, inp.link_duration_s / self.emergency.link_duration_threshold_s)
        ack_factor = min(1.0, inp.link_no_ack_count / self.emergency.link_no_ack_threshold)
        
        # AND 게이트 근사: 모두 높을 때만 높음
        return per_factor * duration_factor * ack_factor
    
    def _link_degraded_prob(self, inp: FallbackRiskInput) -> float:
        """링크 열화 확률: PER 선형"""
        return min(1.0, inp.link_per / 50.0)
    
    def _deception_failure_prob(self, inp: FallbackRiskInput) -> float:
        """기만 실패 확률: 활성 + 검증 위반"""
        if not inp.deception_active:
            return 0.0
        
        base = 0.2  # 기본 위험
        violation_bonus = min(0.6, len(inp.validator_violations) * 0.15)
        return min(1.0, base + violation_bonus)
    
    def _pullup_failure_prob(self, inp: FallbackRiskInput) -> float:
        """풀업 실패 확률: 풀업 상태 + 저고도 + 고하강률"""
        if inp.fsm_state != "PULLUP":
            return 0.0
        
        alt_factor = max(0.0, 1.0 - inp.pullup_alt_m / 50.0)  # 50m 미만에서 증가
        v_down = abs(inp.velocity[2])
        speed_factor = min(1.0, v_down / 15.0)  # 15m/s 하강에서 1
        
        return min(1.0, alt_factor * 0.6 + speed_factor * 0.4)
    
    def _battery_critical_prob(self, inp: FallbackRiskInput) -> float:
        """배터리 임계 확률: % + 전압"""
        if inp.battery_pct >= self.emergency.battery_pct_threshold:
            return 0.0
        
        pct_factor = (self.emergency.battery_pct_threshold - inp.battery_pct) / self.emergency.battery_pct_threshold
        return min(1.0, pct_factor)
    
    def _gps_loss_prob(self, inp: FallbackRiskInput) -> float:
        """GPS 상실 확률"""
        return 0.0 if inp.gps_healthy else 0.3
    
    def _compute_overall_score(self, scenarios: List[RiskScenario]) -> float:
        """가중합 종합 위험도 (0~100)"""
        if not scenarios:
            return 0.0
        
        total_weight = 0.0
        weighted_sum = 0.0
        
        for s in scenarios:
            weight = self.weights.get(s.name, 0.5)
            severity = s.severity
            prob = s.probability
            
            # 위험 기여도 = 확률 × 심각도(1~5) × 가중치
            contribution = prob * severity * weight
            weighted_sum += contribution
            total_weight += weight
        
        if total_weight == 0:
            return 0.0
        
        # 0~100 스케일로 정규화 (최대 기여도 ≈ 5*1.5=7.5)
        normalized = (weighted_sum / total_weight) / 7.5 * 100
        return min(100.0, max(0.0, normalized))
    
    def _decide_action(self, score: float, scenarios: List[RiskScenario], 
                       inp: FallbackRiskInput) -> RecommendedAction:
        """종합 점수 + 시나리오 기반 액션 결정"""
        
        # EMERGENCY 트리거 체크 (AND 게이트와 유사)
        if (inp.link_per > self.emergency.link_per_threshold and 
            inp.link_duration_s > self.emergency.link_duration_threshold_s and
            inp.link_no_ack_count > self.emergency.link_no_ack_threshold):
            return RecommendedAction.EMERGENCY
        
        if inp.battery_pct < self.emergency.battery_pct_threshold:
            return RecommendedAction.EMERGENCY
        
        if inp.fsm_state == "PULLUP" and inp.pullup_alt_m < 30.0 and abs(inp.velocity[2]) > 10.0:
            return RecommendedAction.EMERGENCY
        
        if inp.llm_timeout_count >= self.emergency.llm_timeout_count_threshold and inp.fallback_active:
            return RecommendedAction.EMERGENCY
        
        # 점수 기반
        if score >= 70:
            return RecommendedAction.ABORT
        elif score >= 40:
            return RecommendedAction.MODIFY
        else:
            return RecommendedAction.CONTINUE
    
    def get_stats(self) -> Dict[str, Any]:
        return self.stats.copy()


# 편의 함수
def create_fallback_model(config_path: str = "config/safety/safety_params.yaml") -> FallbackRiskModel:
    from .config import get_safety_config
    config = get_safety_config(config_path)
    return FallbackRiskModel(config)