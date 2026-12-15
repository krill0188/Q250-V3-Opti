"""FallbackRiskModel 단위 테스트 - 결정론적 휴리스틱 검증"""

import pytest
import numpy as np
from safety.fallback_risk import FallbackRiskModel, FallbackRiskInput, create_fallback_model
from safety.config import get_safety_config
from safety.models import RiskScenarioName, RecommendedAction


@pytest.fixture
def config():
    return get_safety_config()


@pytest.fixture
def model(config):
    return FallbackRiskModel(config)


@pytest.fixture
def nominal_input():
    """정상 비행 상태"""
    return FallbackRiskInput(
        position=np.array([0.0, 0.0, -50.0]),
        velocity=np.array([10.0, 0.0, 0.0]),
        battery_pct=80.0,
        apf_vo_status="SAFE",
        link_per=0.01,
        link_rssi=-50.0,
        link_duration_s=0.0,
        link_no_ack_count=0,
        deception_active=False,
        validator_violations=[],
        fsm_state="IDLE",
        pullup_alt_m=100.0,
        gps_healthy=True,
        llm_timeout_count=0,
        fallback_active=False,
        mission_id="test_mission",
    )


@pytest.fixture
def collision_input():
    """충돌 임박 상태 (하강 중, 지형 근접)"""
    return FallbackRiskInput(
        position=np.array([0.0, 0.0, -5.0]),
        velocity=np.array([5.0, 0.0, -3.0]),
        battery_pct=60.0,
        apf_vo_status="CRITICAL",
        link_per=0.02,
        link_rssi=-55.0,
        link_duration_s=0.0,
        link_no_ack_count=0,
        deception_active=False,
        validator_violations=["obstacle_too_close"],
        fsm_state="DIVE_EXECUTE",
        pullup_alt_m=5.0,
        gps_healthy=True,
        llm_timeout_count=0,
        fallback_active=False,
        mission_id="test_mission",
    )


@pytest.fixture
def battery_critical_input():
    """배터리 임계 상태"""
    return FallbackRiskInput(
        position=np.array([0.0, 0.0, -30.0]),
        velocity=np.array([8.0, 0.0, 0.0]),
        battery_pct=10.0,
        apf_vo_status="SAFE",
        link_per=0.05,
        link_rssi=-60.0,
        link_duration_s=0.0,
        link_no_ack_count=0,
        deception_active=True,
        validator_violations=[],
        fsm_state="DIVE_EXECUTE",
        pullup_alt_m=30.0,
        gps_healthy=True,
        llm_timeout_count=0,
        fallback_active=False,
        mission_id="test_mission",
    )


@pytest.fixture
def link_loss_input():
    """링크 두절 상태 (PER 95%, 10초 지속, ACK 15회 실패)"""
    return FallbackRiskInput(
        position=np.array([0.0, 0.0, -40.0]),
        velocity=np.array([5.0, 0.0, 0.0]),
        battery_pct=50.0,
        apf_vo_status="SAFE",
        link_per=95.0,  # percentage 0-100
        link_rssi=-95.0,
        link_duration_s=10.0,
        link_no_ack_count=15,
        deception_active=False,
        validator_violations=[],
        fsm_state="IDLE",
        pullup_alt_m=100.0,
        gps_healthy=True,
        llm_timeout_count=0,
        fallback_active=False,
        mission_id="test_mission",
    )


@pytest.fixture
def llm_timeout_input():
    """LLM 타임아웃 상태 (fallback_active=True로 폴백 모델 강제 활성화)"""
    return FallbackRiskInput(
        position=np.array([0.0, 0.0, -30.0]),
        velocity=np.array([8.0, 0.0, 0.0]),
        battery_pct=60.0,
        apf_vo_status="SAFE",
        link_per=2.0,
        link_rssi=-55.0,
        link_duration_s=0.0,
        link_no_ack_count=0,
        deception_active=False,
        validator_violations=[],
        fsm_state="DIVE_EXECUTE",
        pullup_alt_m=30.0,
        gps_healthy=True,
        llm_timeout_count=5,
        fallback_active=True,
        mission_id="test_mission",
    )


class TestFallbackRiskModel:
    """FallbackRiskModel 기본 동작 테스트"""

    def test_model_creation(self, config):
        model = FallbackRiskModel(config)
        assert model is not None
        assert model.config is config

    def test_create_fallback_model_factory(self, config):
        model = create_fallback_model(config)
        assert isinstance(model, FallbackRiskModel)

    def test_deterministic_same_input_same_output(self, model, nominal_input):
        """동일 입력 → 동일 출력 (결정론성)"""
        result1 = model.analyze(nominal_input)
        result2 = model.analyze(nominal_input)
        assert result1.overall_risk_score == result2.overall_risk_score
        assert result1.recommended_action == result2.recommended_action
        assert len(result1.scenarios) == len(result2.scenarios)
        for s1, s2 in zip(result1.scenarios, result2.scenarios):
            assert s1.name == s2.name
            assert s1.probability == s2.probability

    def test_nominal_flight_low_risk(self, model, nominal_input):
        """정상 비행 → 낮은 위험 점수"""
        result = model.analyze(nominal_input)
        assert result.overall_risk_score < 30.0  # 0-100 스케일
        assert result.recommended_action == RecommendedAction.CONTINUE
        assert result.confidence > 0.5

    def test_collision_terrain_high_risk(self, model, collision_input):
        """지형 충돌 임박 → 높은 위험, COLLISION_TERRAIN 활성화"""
        result = model.analyze(collision_input)
        assert result.overall_risk_score > 30.0
        terrain_scenarios = [s for s in result.scenarios if s.name == RiskScenarioName.COLLISION_TERRAIN]
        assert len(terrain_scenarios) > 0
        assert result.recommended_action in [RecommendedAction.MODIFY, RecommendedAction.ABORT, RecommendedAction.EMERGENCY]

    def test_battery_critical_triggers(self, model, battery_critical_input):
        """배터리 임계 → BATTERY_CRITICAL 활성화"""
        result = model.analyze(battery_critical_input)
        battery_scenarios = [s for s in result.scenarios if s.name == RiskScenarioName.BATTERY_CRITICAL]
        assert len(battery_scenarios) > 0
        assert result.recommended_action in [RecommendedAction.ABORT, RecommendedAction.EMERGENCY]

    def test_link_loss_triggers(self, model, link_loss_input):
        """링크 두절 → LINK_LOSS 활성화"""
        result = model.analyze(link_loss_input)
        link_scenarios = [s for s in result.scenarios if s.name == RiskScenarioName.LINK_LOSS]
        assert len(link_scenarios) > 0
        assert result.recommended_action in [RecommendedAction.ABORT, RecommendedAction.EMERGENCY]

    def test_llm_timeout_triggers(self, model, llm_timeout_input):
        """LLM 타임아웃 → fallback_active 플래그 반영"""
        result = model.analyze(llm_timeout_input)
        assert result.fallback_used is True
        # 폴백 모델은 LLM_FAILURE 시나리오 없음 (LLM 레이어에서 처리)

    def test_risk_score_bounds(self, model):
        """위험 점수는 0.0 ~ 100.0 범위"""
        for _ in range(10):
            inp = FallbackRiskInput(
                position=np.random.randn(3) * 100,
                velocity=np.random.randn(3) * 20,
                battery_pct=np.random.uniform(5, 100),
                apf_vo_status=np.random.choice(["SAFE", "CAUTION", "CRITICAL"]),
                link_per=np.random.uniform(0, 1),
                link_rssi=np.random.uniform(-100, -30),
                link_duration_s=np.random.uniform(0, 30),
                link_no_ack_count=np.random.randint(0, 20),
                deception_active=np.random.choice([True, False]),
                validator_violations=[],
                fsm_state=np.random.choice(["IDLE", "DIVE_EXECUTE", "PULLUP"]),
                pullup_alt_m=np.random.uniform(0, 100),
                gps_healthy=True,
                llm_timeout_count=np.random.randint(0, 5),
                fallback_active=False,
                mission_id="test",
            )
            result = model.analyze(inp)
            assert 0.0 <= result.overall_risk_score <= 100.0
            assert 0.0 <= result.confidence <= 1.0

    def test_processing_time_reasonable(self, model, nominal_input):
        """처리 시간 < 1ms (결정론적 계산)"""
        import time
        start = time.perf_counter()
        for _ in range(100):
            model.analyze(nominal_input)
        elapsed = (time.perf_counter() - start) * 1000
        assert elapsed < 100  # 100회 100ms 내 = 1ms/회

    def test_fallback_active_flag(self, model):
        """fallback_active 플래그 반영"""
        inp = FallbackRiskInput(
            position=np.array([0.0, 0.0, -50.0]),
            velocity=np.array([10.0, 0.0, 0.0]),
            battery_pct=80.0,
            apf_vo_status="SAFE",
            link_per=0.01,
            link_rssi=-50.0,
            link_duration_s=0.0,
            link_no_ack_count=0,
            deception_active=False,
            validator_violations=[],
            fsm_state="IDLE",
            pullup_alt_m=100.0,
            gps_healthy=True,
            llm_timeout_count=0,
            fallback_active=True,
            mission_id="test",
        )
        result = model.analyze(inp)
        assert result.fallback_used is True


class TestFallbackRiskInput:
    """FallbackRiskInput 데이터 클래스 테스트"""

    def test_required_fields(self):
        inp = FallbackRiskInput(
            position=np.zeros(3),
            velocity=np.zeros(3),
            battery_pct=50.0,
            apf_vo_status="SAFE",
            link_per=0.1,
            link_rssi=-60.0,
            link_duration_s=0.0,
            link_no_ack_count=0,
            deception_active=False,
            validator_violations=[],
            fsm_state="IDLE",
            pullup_alt_m=100.0,
            gps_healthy=True,
            llm_timeout_count=0,
            fallback_active=False,
            mission_id="test",
        )
        assert inp.battery_pct == 50.0
        assert inp.link_per == 0.1
        assert inp.fallback_active is False


if __name__ == "__main__":
    pytest.main([__file__, "-v"])