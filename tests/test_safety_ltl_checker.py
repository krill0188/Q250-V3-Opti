"""LTLSafetyChecker 단위 테스트 - BMC 기반 LTL 속성 검증"""

import pytest
import numpy as np
from safety.ltl_checker import LTLSafetyChecker, AbstractState, create_ltl_checker
from safety.config import get_safety_config
from safety.models import SystemState, SafetyViolationSeverity


@pytest.fixture
def config():
    return get_safety_config()


@pytest.fixture
def checker(config):
    return LTLSafetyChecker(config)


@pytest.fixture
def nominal_state():
    """정상 시스템 상태"""
    return SystemState(
        position=np.array([0.0, 0.0, -50.0]),
        velocity=np.array([10.0, 0.0, 0.0]),
        attitude=np.array([0.0, 0.0, 0.0]),
        battery_pct=80.0,
        link_per=0.01,
        link_rssi=-50.0,
        altitude_bucket=4,  # high
        speed_bucket=2,     # medium
        angle_bucket=0,     # level
        collision_imminent=False,
        pullup_triggered=False,
        pullup_complete=False,
        link_lost=False,
        link_restored=False,
        battery_critical=False,
        emergency_land=False,
        deception_active=False,
        speed_violation=False,
        angle_violation=False,
        timestamp=100.0,
    )


@pytest.fixture
def collision_state():
    """충돌 상황"""
    return SystemState(
        position=np.array([0.0, 0.0, -5.0]),
        velocity=np.array([5.0, 0.0, -3.0]),
        attitude=np.array([0.0, 0.0, 0.0]),
        battery_pct=60.0,
        link_per=0.02,
        link_rssi=-55.0,
        altitude_bucket=1,  # critical
        speed_bucket=2,
        angle_bucket=0,
        collision_imminent=True,
        pullup_triggered=False,
        pullup_complete=False,
        link_lost=False,
        link_restored=False,
        battery_critical=False,
        emergency_land=False,
        deception_active=False,
        speed_violation=False,
        angle_violation=False,
        timestamp=120.0,
    )


@pytest.fixture
def pullup_triggered_state():
    """풀업 트리거된 상태"""
    return SystemState(
        position=np.array([0.0, 0.0, -35.0]),
        velocity=np.array([15.0, 0.0, -10.0]),
        attitude=np.array([0.0, -30.0, 0.0]),
        battery_pct=50.0,
        link_per=0.02,
        link_rssi=-55.0,
        altitude_bucket=2,  # low
        speed_bucket=3,     # high
        angle_bucket=2,     # steep_down
        collision_imminent=False,
        pullup_triggered=True,
        pullup_complete=False,
        link_lost=False,
        link_restored=False,
        battery_critical=False,
        emergency_land=False,
        deception_active=False,
        speed_violation=False,
        angle_violation=False,
        timestamp=120.0,
    )


@pytest.fixture
def pullup_complete_state():
    """풀업 완료 상태"""
    state = SystemState(
        position=np.array([0.0, 0.0, -60.0]),
        velocity=np.array([10.0, 0.0, 2.0]),
        attitude=np.array([0.0, 10.0, 0.0]),
        battery_pct=50.0,
        link_per=0.02,
        link_rssi=-55.0,
        altitude_bucket=3,  # medium
        speed_bucket=2,
        angle_bucket=1,     # climb
        collision_imminent=False,
        pullup_triggered=False,
        pullup_complete=True,
        link_lost=False,
        link_restored=False,
        battery_critical=False,
        emergency_land=False,
        deception_active=False,
        speed_violation=False,
        angle_violation=False,
        timestamp=125.0,
    )
    return state


@pytest.fixture
def link_lost_state():
    """링크 두절 상태"""
    return SystemState(
        position=np.array([0.0, 0.0, -40.0]),
        velocity=np.array([5.0, 0.0, 0.0]),
        attitude=np.array([0.0, 0.0, 0.0]),
        battery_pct=50.0,
        link_per=0.95,
        link_rssi=-95.0,
        altitude_bucket=3,
        speed_bucket=1,
        angle_bucket=0,
        collision_imminent=False,
        pullup_triggered=False,
        pullup_complete=False,
        link_lost=True,
        link_restored=False,
        battery_critical=False,
        emergency_land=False,
        deception_active=False,
        speed_violation=False,
        angle_violation=False,
        timestamp=180.0,
    )


class TestLTLSafetyChecker:
    """LTLSafetyChecker 기본 동작 테스트"""

    def test_checker_creation(self, config):
        checker = LTLSafetyChecker(config)
        assert checker is not None
        assert checker.config is config
        assert checker.horizon == 50

    def test_create_ltl_checker_factory(self, config):
        checker = create_ltl_checker(config)
        assert isinstance(checker, LTLSafetyChecker)

    def test_abstract_state_creation(self, checker, nominal_state):
        """시스템 상태 → 추상 상태 변환"""
        abs_state = checker.abstract_state(nominal_state)
        assert isinstance(abs_state, AbstractState)
        assert isinstance(abs_state.altitude_bucket, int)
        assert isinstance(abs_state.speed_bucket, int)
        assert isinstance(abs_state.angle_bucket, int)

    def test_nominal_state_no_violations(self, checker, nominal_state):
        """정상 상태 → 위반 없음"""
        violations = checker.check_step(nominal_state)
        assert len(violations) == 0

    def test_collision_detected(self, checker, collision_state):
        """충돌 상태 → 충돌 위반 검출"""
        violations = checker.check_step(collision_state)
        collision_violations = [v for v in violations if v.property_id == "P_COLLISION_FREE"]
        assert len(collision_violations) > 0
        assert collision_violations[0].severity == SafetyViolationSeverity.CRITICAL

    def test_pullup_triggered_tracks_pending(self, checker, pullup_triggered_state):
        """풀업 트리거 → 대기 중 추적"""
        violations = checker.check_step(pullup_triggered_state)
        # 풀업 트리거 시 pending 설정, 완료까지 위반 보고 안 함
        # (BMC는 호라이즌 내 완료 확인)
        assert checker.property_watchers["P_PULLUP_COMPLETION"]["pending_pullup"] is True

    def test_pullup_complete_clears_pending(self, checker, pullup_triggered_state, pullup_complete_state):
        """풀업 완료 → 대기 해제"""
        checker.check_step(pullup_triggered_state)
        assert checker.property_watchers["P_PULLUP_COMPLETION"]["pending_pullup"] is True
        
        violations = checker.check_step(pullup_complete_state)
        # 완료 시 pending 해제
        assert checker.property_watchers["P_PULLUP_COMPLETION"]["pending_pullup"] is False

    def test_link_lost_tracks_recovery(self, checker, link_lost_state):
        """링크 두절 → 복구 대기 추적"""
        violations = checker.check_step(link_lost_state)
        watcher = checker.property_watchers["P_LINK_RECOVERY"]
        assert watcher["link_lost_step"] is not None

    def test_bmc_horizon_respected(self, checker):
        """BMC 호라이즌 = 50 스텝"""
        assert checker.horizon == 50

    def test_deterministic_check(self, checker, nominal_state):
        """동일 입력 → 동일 검증 결과"""
        checker2 = LTLSafetyChecker(checker.config)
        violations1 = checker.check_step(nominal_state)
        violations2 = checker2.check_step(nominal_state)
        assert len(violations1) == len(violations2)

    def test_property_ids_known(self, checker):
        """5개 속성 ID 확인"""
        expected_ids = {
            "P_COLLISION_FREE",
            "P_PULLUP_COMPLETION", 
            "P_LINK_RECOVERY",
            "P_BATTERY_EMERGENCY",
            "P_DECEPTION_CONSTRAINTS",
        }
        assert set(checker.PROPERTY_IDS.values()) == expected_ids


class TestAbstractState:
    """AbstractState 추상화 버킷 테스트"""

    def test_buckets_are_integers(self, checker, nominal_state):
        """버킷이 정수형"""
        abs_state = checker.abstract_state(nominal_state)
        assert isinstance(abs_state.altitude_bucket, int)
        assert isinstance(abs_state.speed_bucket, int)
        assert isinstance(abs_state.angle_bucket, int)

    def test_hashable(self, checker, nominal_state):
        """해시 가능 (집합/딕셔너리 키 사용 가능)"""
        abs_state = checker.abstract_state(nominal_state)
        d = {abs_state: "test"}
        assert abs_state in d


if __name__ == "__main__":
    pytest.main([__file__, "-v"])