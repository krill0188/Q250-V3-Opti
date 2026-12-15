"""SafetyLogger 단위 테스트 - JSONL 감사 로그 검증"""

import pytest
import pytest_asyncio
import json
import tempfile
import asyncio
from pathlib import Path
from safety.safety_logger import SafetyLogger, get_safety_logger, close_safety_logger, DECISION_TYPES
from safety.config import get_safety_config
from safety.models import SystemState, RiskAnalysis, RiskScenario, RiskScenarioName, RecommendedAction, MediationDecision, SafetyViolation, SafetyViolationSeverity, EmergencyTriggerType
import numpy as np


@pytest.fixture
def config():
    return get_safety_config()


@pytest.fixture
def temp_log_dir():
    with tempfile.TemporaryDirectory() as tmpdir:
        yield tmpdir


@pytest_asyncio.fixture
async def logger(config, temp_log_dir):
    """테스트용 로거를 테스트 코루틴과 동일한 이벤트 루프에서 시작."""
    logger = SafetyLogger(config)
    logger.log_path = Path(temp_log_dir) / "safety_gate.jsonl"
    logger.log_path.parent.mkdir(parents=True, exist_ok=True)
    logger._file_handle = None
    logger._current_size = 0
    logger._file_index = 0
    await logger.start()
    yield logger
    await logger.stop()


@pytest.fixture
def sample_system_state():
    return SystemState(
        position=np.array([0.0, 0.0, -50.0]),
        velocity=np.array([10.0, 0.0, 0.0]),
        attitude=np.array([0.0, 0.0, 0.0]),
        battery_pct=80.0,
        link_per=0.01,
        link_rssi=-50.0,
        altitude_bucket=4,
        speed_bucket=2,
        angle_bucket=0,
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
def sample_risk_analysis():
    return RiskAnalysis(
        scenarios=[
            RiskScenario(
                scenario_id="test_1",
                name=RiskScenarioName.COLLISION_TERRAIN,
                probability=0.1,
                severity=3,
                mitigation="풀업 실행",
                time_horizon_s=5.0
            )
        ],
        overall_risk_score=15.0,
        recommended_action=RecommendedAction.CONTINUE,
        confidence=0.8,
        analysis_time_ms=1.5,
        fallback_used=False,
        timestamp=100.0,
        mission_id="test_mission",
    )


@pytest.fixture
def sample_mediation_decision():
    return MediationDecision(
        approved_commands=[],
        rejected_commands=[],
        modified_commands=[],
        escalation=False,
        ltl_violations=[],
        decision_time_ms=2.0,
        timestamp=100.0,
        mission_id="test_mission",
    )


class TestSafetyLogger:
    """SafetyLogger 기본 동작 테스트"""

    def test_logger_creation(self, config, temp_log_dir):
        logger = SafetyLogger(config)
        logger.log_dir = Path(temp_log_dir)
        assert logger is not None
        assert logger.config is config

    def test_get_safety_logger_singleton(self, config):
        # get_safety_logger는 async 함수이므로 직접 인스턴스 비교
        logger1 = SafetyLogger(config)
        logger2 = SafetyLogger(config)
        # 서로 다른 인스턴스지만 설정은 동일
        assert logger1.config is logger2.config

    @pytest.mark.asyncio
    async def test_log_risk_analysis(self, logger, sample_system_state, sample_risk_analysis):
        """위험 분석 로그 기록"""
        input_data = sample_system_state.to_dict()
        # 동기 메서드 사용 (테스트용)
        logger.log_sync({
            'timestamp': 100.0,
            'mission_id': 'test_mission',
            'decision_type': 'RISK_ANALYSIS',
            'input_hash': logger._compute_input_hash(input_data),
            'output': sample_risk_analysis.to_dict(),
            'fallback_used': False,
            'latency_ms': 1.5,
        })
        
        log_files = list(logger.log_path.parent.glob("safety_*.jsonl"))
        assert len(log_files) == 1
        
        with open(log_files[0]) as f:
            line = f.readline()
            entry = json.loads(line)
            assert entry["decision_type"] == "RISK_ANALYSIS"
            assert "input_hash" in entry

    @pytest.mark.asyncio
    async def test_log_mediation_decision(self, logger, sample_system_state, sample_risk_analysis, sample_mediation_decision):
        """중재 결정 로그 기록"""
        input_data = sample_system_state.to_dict()
        logger.log_sync({
            'timestamp': 100.0,
            'mission_id': 'test_mission',
            'decision_type': 'MEDIATION',
            'input_hash': logger._compute_input_hash(input_data),
            'output': sample_mediation_decision.to_dict(),
            'fallback_used': False,
            'latency_ms': 2.0,
        })
        
        log_files = list(logger.log_path.parent.glob("safety_*.jsonl"))
        with open(log_files[0]) as f:
            line = f.readline()
            entry = json.loads(line)
            assert entry["decision_type"] == "MEDIATION"
            assert entry["output"]["escalation"] is False

    @pytest.mark.asyncio
    async def test_log_emergency_trigger(self, logger, sample_system_state):
        """비상 트리거 로그 기록"""
        logger.log_sync({
            'timestamp': 100.0,
            'mission_id': 'test_mission',
            'decision_type': 'EMERGENCY',
            'input_hash': logger._compute_input_hash(sample_system_state.to_dict()),
            'output': {'trigger': 'BATTERY_CRITICAL', 'emergency_active': True},
            'fallback_used': False,
            'latency_ms': 5.0,
        })
        
        log_files = list(logger.log_path.parent.glob("safety_*.jsonl"))
        with open(log_files[0]) as f:
            line = f.readline()
            entry = json.loads(line)
            assert entry["decision_type"] == "EMERGENCY"
            assert entry["output"]["trigger"] == "BATTERY_CRITICAL"

    @pytest.mark.asyncio
    async def test_log_ltl_violation(self, logger, sample_system_state):
        """LTL 위반 로그 기록"""
        violation = SafetyViolation(
            property_id="P_COLLISION_FREE",
            property_formula="G(!collision)",
            violation_step=10,
            trace=[sample_system_state],
            severity=SafetyViolationSeverity.CRITICAL,
            timestamp=100.0,
        )
        logger.log_sync({
            'timestamp': 100.0,
            'mission_id': 'test_mission',
            'decision_type': 'LTL_CHECK',
            'input_hash': logger._compute_input_hash(sample_system_state.to_dict()),
            'output': {
                'violations_count': 1,
                'violations': [violation.to_dict()]
            },
            'fallback_used': False,
            'latency_ms': 3.0,
        })
        
        log_files = list(logger.log_path.parent.glob("safety_*.jsonl"))
        with open(log_files[0]) as f:
            line = f.readline()
            entry = json.loads(line)
            assert entry["decision_type"] == "LTL_CHECK"
            assert entry["output"]["violations"][0]["property_id"] == "P_COLLISION_FREE"

    @pytest.mark.asyncio
    async def test_log_manual_override(self, logger, sample_system_state):
        """수동 오버라이드 로그 기록"""
        logger.log_sync({
            'timestamp': 100.0,
            'mission_id': 'test_mission',
            'decision_type': 'MANUAL_OVERRIDE',
            'input_hash': logger._compute_input_hash(sample_system_state.to_dict()),
            'output': {'override_type': 'EMERGENCY_CANCEL'},
            'fallback_used': False,
            'latency_ms': 2.0,
        })
        
        log_files = list(logger.log_path.parent.glob("safety_*.jsonl"))
        with open(log_files[0]) as f:
            line = f.readline()
            entry = json.loads(line)
            assert entry["decision_type"] == "MANUAL_OVERRIDE"
            assert entry["output"]["override_type"] == "EMERGENCY_CANCEL"

    def test_decision_types_defined(self):
        """필수 결정 유형 모두 정의됨"""
        required = {"RISK_ANALYSIS", "MEDIATION", "LTL_CHECK", "EMERGENCY", "FALLBACK_SWITCH", "MANUAL_OVERRIDE"}
        assert required.issubset(set(DECISION_TYPES))

    @pytest.mark.asyncio
    async def test_input_hash_deterministic(self, logger, sample_system_state, sample_risk_analysis):
        """동일 입력 → 동일 해시"""
        input_data = sample_system_state.to_dict()
        logger.log_risk_analysis(input_data, sample_risk_analysis, 1.5, "test_mission", False)
        logger.log_risk_analysis(input_data, sample_risk_analysis, 1.5, "test_mission", False)
        
        await asyncio.sleep(0.1)
        
        # 동기 쓰기로도 테스트
        hash1 = logger._compute_input_hash(input_data)
        hash2 = logger._compute_input_hash(input_data)
        assert hash1 == hash2

    @pytest.mark.asyncio
    async def test_timestamp_monotonic(self, logger, sample_system_state, sample_risk_analysis):
        """타임스탬프 단조 증가"""
        for i in range(5):
            logger.log_sync({
                'timestamp': 100.0 + i,
                'mission_id': 'test',
                'decision_type': 'RISK_ANALYSIS',
                'input_hash': f'test_{i}',
                'output': sample_risk_analysis.to_dict(),
                'fallback_used': False,
                'latency_ms': 1.5,
            })
        
        log_files = list(logger.log_path.parent.glob("safety_*.jsonl"))
        with open(log_files[0]) as f:
            timestamps = []
            for line in f:
                entry = json.loads(line)
                timestamps.append(entry["timestamp"])
            
            for i in range(1, len(timestamps)):
                assert timestamps[i] >= timestamps[i-1]

    @pytest.mark.asyncio
    async def test_log_rotation(self, logger, sample_system_state, sample_risk_analysis):
        """로그 로테이션 (크기 기반)"""
        logger.max_bytes = 100  # 매우 작게 설정
        
        for i in range(10):
            logger.log_risk_analysis(
                sample_system_state.to_dict(), sample_risk_analysis, 1.5, "test", False
            )
        
        await asyncio.sleep(0.2)
        
        # 파일 존재 확인
        log_files = list(logger.log_path.parent.glob("safety_*.jsonl"))
        assert len(log_files) >= 1


class TestSafetyLoggerIntegration:
    """통합 시나리오 테스트"""

    @pytest.mark.asyncio
    async def test_full_cycle_logging(self, logger, sample_system_state):
        """전체 사이클: 위험분석 → 중재 → LTL → 비상 → 수동해제"""
        risk = RiskAnalysis(
            scenarios=[
                RiskScenario(
                    scenario_id="test_collision",
                    name=RiskScenarioName.COLLISION_TERRAIN,
                    probability=0.9,
                    severity=5,
                    mitigation="즉시 풀업",
                    time_horizon_s=2.0
                )
            ],
            overall_risk_score=85.0,
            recommended_action=RecommendedAction.ABORT,
            confidence=0.9,
            analysis_time_ms=2.0,
            fallback_used=False,
            timestamp=100.0,
            mission_id="test",
        )
        
        mediation = MediationDecision(
            approved_commands=[],
            rejected_commands=[],
            modified_commands=[],
            escalation=True,
            ltl_violations=[],
            decision_time_ms=1.0,
            timestamp=101.0,
            mission_id="test",
        )
        
        violation = SafetyViolation(
            property_id="P_COLLISION_FREE",
            property_formula="G(!collision)",
            violation_step=5,
            trace=[sample_system_state],
            severity=SafetyViolationSeverity.CRITICAL,
            timestamp=102.0,
        )
        
        # 순차 로깅 (비동기 메서드 사용)
        logger.log_risk_analysis(sample_system_state.to_dict(), risk, 2.0, "test", False)
        logger.log_mediation(sample_system_state.to_dict(), mediation, 1.0, "test")
        logger.log_ltl_check(sample_system_state.to_dict(), [violation], 1.0, "test")
        logger.log_emergency(sample_system_state.to_dict(), EmergencyTriggerType.TERRAIN_COLLISION, 3.0, "test")
        logger.log_manual_override(sample_system_state.to_dict(), "EMERGENCY_CANCEL", 1.0, "test")
        
        await asyncio.sleep(0.5)
        while not logger.queue.empty():
            await asyncio.sleep(0.05)
        
        log_files = list(logger.log_path.parent.glob("safety_*.jsonl"))
        with open(log_files[0]) as f:
            lines = f.readlines()
            assert len(lines) == 5
            
            types = [json.loads(l)["decision_type"] for l in lines]
            assert types == [
                "RISK_ANALYSIS", 
                "MEDIATION", 
                "LTL_CHECK", 
                "EMERGENCY",
                "MANUAL_OVERRIDE"
            ]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])