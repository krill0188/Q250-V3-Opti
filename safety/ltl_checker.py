"""Phase 6: LTL 안전 속성 검증기 (FR-04)"""

from typing import Dict, List, Set, Tuple, Optional, Any
from dataclasses import dataclass
from collections import deque
import numpy as np
from numpy.typing import NDArray
import time

from .config import get_safety_config, SafetyGateConfig
from .models import SystemState, SafetyViolation, SafetyViolationSeverity


@dataclass
class AbstractState:
    """추상화된 이산 상태 (LTL 검증용)"""
    altitude_bucket: int
    speed_bucket: int
    angle_bucket: int
    
    # 불리언 플래그
    collision_imminent: bool
    pullup_triggered: bool
    pullup_complete: bool
    link_lost: bool
    link_restored: bool
    battery_critical: bool
    emergency_land: bool
    deception_active: bool
    speed_violation: bool
    angle_violation: bool
    
    def to_tuple(self) -> Tuple:
        """해시 가능한 튜플로 변환"""
        return (
            self.altitude_bucket, self.speed_bucket, self.angle_bucket,
            self.collision_imminent, self.pullup_triggered, self.pullup_complete,
            self.link_lost, self.link_restored, self.battery_critical,
            self.emergency_land, self.deception_active,
            self.speed_violation, self.angle_violation
        )
    
    def __hash__(self):
        return hash(self.to_tuple())
    
    def __eq__(self, other):
        return self.to_tuple() == other.to_tuple()


class LTLSafetyChecker:
    """
    LTL 안전 속성 검증기 (Bounded Model Checking)
    
    핵심 속성 (하드코딩, 수정 불가):
    1. G(!collision) - 항상 충돌 없음
    2. G(pullup_triggered -> F pullup_complete) - 풀업 트리거되면 결국 완료
    3. G(link_lost -> F(link_restored | emergency_land)) - 링크 두절 시 복구 또는 비상착륙
    4. G(battery_critical -> F emergency_land) - 배터리 임계 시 비상착륙
    5. G(deception_active -> (speed <= max_speed && angle <= max_angle)) - 기만 중 제약 만족
    
    알고리즘: 전방 심볼릭 실행 (horizon 제한)
    """
    
    PROPERTY_IDS = {
        "G(!collision)": "P_COLLISION_FREE",
        "G(pullup_triggered -> F pullup_complete)": "P_PULLUP_COMPLETION",
        "G(link_lost -> F(link_restored | emergency_land))": "P_LINK_RECOVERY",
        "G(battery_critical -> F emergency_land)": "P_BATTERY_EMERGENCY",
        "G(deception_active -> (speed <= max_speed && angle <= max_angle))": "P_DECEPTION_CONSTRAINTS",
    }
    
    def __init__(self, config: SafetyGateConfig = None):
        self.config = config or get_safety_config()
        self.horizon = self.config.ltl_horizon
        self.abstraction = self.config.abstraction
        
        # 상태 추적
        self.state_history: deque = deque(maxlen=self.horizon)
        self.violation_history: List[SafetyViolation] = []
        self.max_violations = 100
        
        # 속성별 감시 상태
        self.property_watchers = {
            "P_COLLISION_FREE": {"active": True, "triggered": False},
            "P_PULLUP_COMPLETION": {"active": True, "pending_pullup": False},
            "P_LINK_RECOVERY": {"active": True, "link_lost_step": None},
            "P_BATTERY_EMERGENCY": {"active": True, "battery_critical_step": None},
            "P_DECEPTION_CONSTRAINTS": {"active": True},
        }
        
        # 통계
        self.stats = {
            'total_checks': 0,
            'violations_found': 0,
            'by_property': {pid: 0 for pid in self.PROPERTY_IDS.values()},
        }
    
    def abstract_state(self, state: SystemState) -> AbstractState:
        """연속 상태 → 이산 추상화 상태"""
        return AbstractState(
            altitude_bucket=int(abs(state.position[2]) / self.abstraction.altitude_bucket_m),
            speed_bucket=int(np.linalg.norm(state.velocity) / self.abstraction.speed_bucket_mps),
            angle_bucket=int(abs(np.degrees(np.arctan2(abs(state.velocity[2]), 
                                                      np.linalg.norm(state.velocity[:2])))) 
                          / self.abstraction.angle_bucket_deg),
            collision_imminent=state.collision_imminent,
            pullup_triggered=state.pullup_triggered,
            pullup_complete=state.pullup_complete,
            link_lost=state.link_lost,
            link_restored=state.link_restored,
            battery_critical=state.battery_critical,
            emergency_land=state.emergency_land,
            deception_active=state.deception_active,
            speed_violation=state.speed_violation,
            angle_violation=state.angle_violation,
        )
    
    def check_step(self, state: SystemState) -> List[SafetyViolation]:
        """단일 스텝 검증 (호라이즌 내)"""
        self.stats['total_checks'] += 1
        
        # 추상화 상태 생성 및 히스토리 추가
        abs_state = self.abstract_state(state)
        self.state_history.append((abs_state, state, time.time()))
        
        violations = []
        
        # 각 속성 검증
        violations.extend(self._check_collision_free(abs_state, state))
        violations.extend(self._check_pullup_completion(abs_state, state))
        violations.extend(self._check_link_recovery(abs_state, state))
        violations.extend(self._check_battery_emergency(abs_state, state))
        violations.extend(self._check_deception_constraints(abs_state, state))
        
        # 위반 기록
        for v in violations:
            self.violation_history.append(v)
            if len(self.violation_history) > self.max_violations:
                self.violation_history.pop(0)
            self.stats['violations_found'] += 1
            self.stats['by_property'][v.property_id] += 1
        
        return violations
    
    def _check_collision_free(self, abs_state: AbstractState, 
                              state: SystemState) -> List[SafetyViolation]:
        """P1: G(!collision) - 충돌 없음"""
        violations = []
        
        if abs_state.collision_imminent:
            violations.append(SafetyViolation(
                property_id="P_COLLISION_FREE",
                property_formula="G(!collision)",
                violation_step=len(self.state_history) - 1,
                trace=[s[1] for s in self.state_history],
                severity=SafetyViolationSeverity.CRITICAL,
            ))
        
        return violations
    
    def _check_pullup_completion(self, abs_state: AbstractState, 
                                 state: SystemState) -> List[SafetyViolation]:
        """P2: G(pullup_triggered -> F pullup_complete)"""
        violations = []
        watcher = self.property_watchers["P_PULLUP_COMPLETION"]
        
        # 풀업 트리거 감지
        if abs_state.pullup_triggered and not watcher["pending_pullup"]:
            watcher["pending_pullup"] = True
            watcher["trigger_step"] = len(self.state_history) - 1
        
        # 풀업 완료 감지
        if watcher["pending_pullup"] and abs_state.pullup_complete:
            watcher["pending_pullup"] = False
            watcher["trigger_step"] = None
        
        # 호라이즌 내 완료되지 않은 경우 위반
        if watcher["pending_pullup"]:
            steps_since_trigger = len(self.state_history) - 1 - watcher["trigger_step"]
            if steps_since_trigger >= self.horizon:
                violations.append(SafetyViolation(
                    property_id="P_PULLUP_COMPLETION",
                    property_formula="G(pullup_triggered -> F pullup_complete)",
                    violation_step=watcher["trigger_step"],
                    trace=[s[1] for s in self.state_history],
                    severity=SafetyViolationSeverity.CRITICAL,
                ))
                watcher["pending_pullup"] = False  # 한 번만 보고
        
        return violations
    
    def _check_link_recovery(self, abs_state: AbstractState, 
                            state: SystemState) -> List[SafetyViolation]:
        """P3: G(link_lost -> F(link_restored | emergency_land))"""
        violations = []
        watcher = self.property_watchers["P_LINK_RECOVERY"]
        
        # 링크 두절 감지
        if abs_state.link_lost and watcher["link_lost_step"] is None:
            watcher["link_lost_step"] = len(self.state_history) - 1
        
        # 복구 또는 비상착륙 감지
        if watcher["link_lost_step"] is not None:
            if abs_state.link_restored or abs_state.emergency_land:
                watcher["link_lost_step"] = None
            else:
                steps_since_lost = len(self.state_history) - 1 - watcher["link_lost_step"]
                if steps_since_lost >= self.horizon:
                    violations.append(SafetyViolation(
                        property_id="P_LINK_RECOVERY",
                        property_formula="G(link_lost -> F(link_restored | emergency_land))",
                        violation_step=watcher["link_lost_step"],
                        trace=[s[1] for s in self.state_history],
                        severity=SafetyViolationSeverity.CRITICAL,
                    ))
                    watcher["link_lost_step"] = None
        
        return violations
    
    def _check_battery_emergency(self, abs_state: AbstractState, 
                                state: SystemState) -> List[SafetyViolation]:
        """P4: G(battery_critical -> F emergency_land)"""
        violations = []
        watcher = self.property_watchers["P_BATTERY_EMERGENCY"]
        
        # 배터리 임계 감지
        if abs_state.battery_critical and watcher["battery_critical_step"] is None:
            watcher["battery_critical_step"] = len(self.state_history) - 1
        
        # 비상착륙 감지
        if watcher["battery_critical_step"] is not None:
            if abs_state.emergency_land:
                watcher["battery_critical_step"] = None
            else:
                steps_since_critical = len(self.state_history) - 1 - watcher["battery_critical_step"]
                if steps_since_critical >= self.horizon:
                    violations.append(SafetyViolation(
                        property_id="P_BATTERY_EMERGENCY",
                        property_formula="G(battery_critical -> F emergency_land)",
                        violation_step=watcher["battery_critical_step"],
                        trace=[s[1] for s in self.state_history],
                        severity=SafetyViolationSeverity.CRITICAL,
                    ))
                    watcher["battery_critical_step"] = None
        
        return violations
    
    def _check_deception_constraints(self, abs_state: AbstractState, 
                                    state: SystemState) -> List[SafetyViolation]:
        """P5: G(deception_active -> (speed <= max_speed && angle <= max_angle))"""
        violations = []
        
        if abs_state.deception_active:
            if abs_state.speed_violation:
                violations.append(SafetyViolation(
                    property_id="P_DECEPTION_CONSTRAINTS",
                    property_formula="G(deception_active -> (speed <= max_speed && angle <= max_angle))",
                    violation_step=len(self.state_history) - 1,
                    trace=[s[1] for s in self.state_history],
                    severity=SafetyViolationSeverity.WARNING,
                ))
            
            if abs_state.angle_violation:
                violations.append(SafetyViolation(
                    property_id="P_DECEPTION_CONSTRAINTS",
                    property_formula="G(deception_active -> (speed <= max_speed && angle <= max_angle))",
                    violation_step=len(self.state_history) - 1,
                    trace=[s[1] for s in self.state_history],
                    severity=SafetyViolationSeverity.WARNING,
                ))
        
        return violations
    
    def get_violations(self, property_id: str = None, 
                       since_step: int = None) -> List[SafetyViolation]:
        """위반 내역 조회"""
        result = self.violation_history
        
        if property_id:
            result = [v for v in result if v.property_id == property_id]
        
        if since_step is not None:
            result = [v for v in result if v.violation_step >= since_step]
        
        return result
    
    def get_stats(self) -> Dict[str, Any]:
        return self.stats.copy()
    
    def reset(self):
        """상태 리셋 (새 미션 시작 시)"""
        self.state_history.clear()
        self.violation_history.clear()
        for watcher in self.property_watchers.values():
            if "pending_pullup" in watcher:
                watcher["pending_pullup"] = False
            if "trigger_step" in watcher:
                watcher["trigger_step"] = None
            if "link_lost_step" in watcher:
                watcher["link_lost_step"] = None
            if "battery_critical_step" in watcher:
                watcher["battery_critical_step"] = None


# 편의 함수
def create_ltl_checker(config_path: str = "config/safety/safety_params.yaml") -> LTLSafetyChecker:
    from .config import get_safety_config
    config = get_safety_config(config_path)
    return LTLSafetyChecker(config)