"""EmergencyHandler 단위 테스트 - AND 게이트 트리거 검증"""

import pytest
import asyncio
from unittest.mock import Mock, AsyncMock
from safety.emergency_handler import EmergencyHandler, EmergencyState, EmergencyTriggerType, create_emergency_handler
from safety.config import get_safety_config


@pytest.fixture
def config():
    return get_safety_config()


@pytest.fixture
def handler(config):
    """테스트용 핸들러 (Mock 의존성 주입)"""
    h = EmergencyHandler(config)
    # Mock 의존성 주입
    h.silvus_manager = Mock()
    h.silvus_manager.link_monitor = Mock()
    h.silvus_manager.link_monitor.get_current_quality.return_value = None
    h.dive_controller = Mock()
    h.dive_controller.current_vehicle_state = None
    h.dive_controller.fsm = Mock()
    h.dive_controller.fsm.get_state.return_value.name = "IDLE"
    h.dive_controller.fsm.set_pullup_triggered = Mock()
    h.dive_controller.fsm.update = Mock()
    h.dive_controller.fsm.force_transition = Mock()
    h.dive_controller.pullup_controller = Mock()
    h.mavlink_bridge = Mock()
    h.mavlink_bridge.send_set_mode = AsyncMock()
    h.deception_engine = Mock()
    h.deception_engine.stop = AsyncMock()
    h.silvus_manager.message_queue = []
    h.silvus_manager.send_emergency_stop = Mock()
    h.logger = Mock()
    h.logger.log_emergency = AsyncMock()
    h.logger.log_manual_override = AsyncMock()
    h.logger.start = AsyncMock()
    h.logger.stop = AsyncMock()
    return h


@pytest.fixture
def mock_quality():
    """Mock 링크 품질"""
    q = Mock()
    q.per_pct = 95.0
    q.duration_s = 10.0
    q.no_ack_count = 15
    return q


@pytest.fixture
def mock_vehicle_state():
    """Mock 기체 상태"""
    import numpy as np
    v = Mock()
    v.battery_pct = 10.0
    v.cell_voltage_v = 3.2
    v.charging = False
    v.position = np.array([0.0, 0.0, -5.0])
    v.velocity = np.array([0.0, 0.0, -15.0])
    return v


@pytest.fixture
def mock_fsm():
    """Mock FSM 상태"""
    f = Mock()
    f.get_state.return_value.name = "DIVE_EXECUTE"
    f.set_pullup_triggered = Mock()
    f.update = Mock()
    f.force_transition = Mock()
    return f


class TestEmergencyHandler:
    """EmergencyHandler 기본 동작 테스트"""

    def test_handler_creation(self, config):
        handler = EmergencyHandler(config)
        assert handler is not None
        assert handler.config is config
        assert handler.state == EmergencyState.NORMAL

    def test_create_emergency_handler_factory(self, config):
        handler = create_emergency_handler(config)
        assert isinstance(handler, EmergencyHandler)

    @pytest.mark.asyncio
    async def test_normal_state_no_trigger(self, handler):
        """정상 상태 → 트리거 없음"""
        handler.silvus_manager.link_monitor.get_current_quality.return_value = None
        handler.dive_controller.current_vehicle_state = None
        
        await handler._check_triggers()
        assert handler.state == EmergencyState.NORMAL

    @pytest.mark.asyncio
    async def test_link_loss_trigger(self, handler):
        """링크 두절 조건 만족 → 비상 활성화"""
        quality = Mock()
        quality.per_pct = 95.0
        quality.duration_s = 10.0
        quality.no_ack_count = 15
        handler.silvus_manager.link_monitor.get_current_quality.return_value = quality
        
        await handler._check_triggers()
        assert handler.state == EmergencyState.ACTIVE
        assert handler.active_trigger == EmergencyTriggerType.LINK_LOSS

    @pytest.mark.asyncio
    async def test_battery_critical_trigger(self, handler):
        """배터리 임계 조건 만족 → 비상 활성화"""
        vehicle_state = Mock()
        vehicle_state.battery_pct = 10.0
        vehicle_state.cell_voltage_v = 3.2
        vehicle_state.charging = False
        handler.dive_controller.current_vehicle_state = vehicle_state
        
        # 링크 두절 체크가 먼저 실행되므로 품질 None으로 설정
        handler.silvus_manager.link_monitor.get_current_quality.return_value = None
        
        await handler._check_triggers()
        assert handler.state == EmergencyState.ACTIVE
        assert handler.active_trigger == EmergencyTriggerType.BATTERY_CRITICAL

    @pytest.mark.asyncio
    async def test_terrain_collision_trigger(self, handler):
        """지형 충돌 조건 만족 → 비상 활성화"""
        vehicle_state = Mock()
        import numpy as np
        vehicle_state.position = np.array([0.0, 0.0, -5.0])
        vehicle_state.velocity = np.array([0.0, 0.0, -15.0])
        handler.dive_controller.current_vehicle_state = vehicle_state
        handler.dive_controller.fsm.get_state.return_value.name = "DIVE_EXECUTE"
        
        # 이전 체크들이 False 반환하도록
        handler.silvus_manager.link_monitor.get_current_quality.return_value = None
        handler.dive_controller.current_vehicle_state = vehicle_state  # battery check용
        vehicle_state.battery_pct = 50.0
        vehicle_state.cell_voltage_v = 3.7
        vehicle_state.charging = False
        
        await handler._check_triggers()
        assert handler.state == EmergencyState.ACTIVE
        assert handler.active_trigger == EmergencyTriggerType.TERRAIN_COLLISION

    @pytest.mark.asyncio
    async def test_llm_failure_trigger(self, handler):
        """LLM 다중 실패 → 비상 활성화"""
        handler.update_llm_status(timeout_count=5, fallback_active=True)
        
        # 이전 체크들이 False 반환하도록
        handler.silvus_manager.link_monitor.get_current_quality.return_value = None
        vehicle_state = Mock()
        vehicle_state.battery_pct = 50.0
        vehicle_state.cell_voltage_v = 3.7
        vehicle_state.charging = False
        import numpy as np
        vehicle_state.velocity = np.array([0.0, 0.0, 0.0])
        vehicle_state.position = np.array([0.0, 0.0, -50.0])
        handler.dive_controller.current_vehicle_state = vehicle_state
        handler.dive_controller.fsm.get_state.return_value.name = "IDLE"
        
        await handler._check_triggers()
        assert handler.state == EmergencyState.ACTIVE
        assert handler.active_trigger == EmergencyTriggerType.LLM_FAILURE

    @pytest.mark.asyncio
    async def test_mediation_rejection_trigger(self, handler):
        """중재자 2회 P0 거부 → 비상 활성화"""
        handler.update_mediation_status(rejected_count=3, last_p0_violation=True)
        
        # 이전 체크들이 False 반환하도록
        handler.silvus_manager.link_monitor.get_current_quality.return_value = None
        vehicle_state = Mock()
        vehicle_state.battery_pct = 50.0
        vehicle_state.cell_voltage_v = 3.7
        vehicle_state.charging = False
        import numpy as np
        vehicle_state.velocity = np.array([0.0, 0.0, 0.0])
        vehicle_state.position = np.array([0.0, 0.0, -50.0])
        handler.dive_controller.current_vehicle_state = vehicle_state
        handler.dive_controller.fsm.get_state.return_value.name = "IDLE"
        
        await handler._check_triggers()
        assert handler.state == EmergencyState.ACTIVE
        assert handler.active_trigger == EmergencyTriggerType.MEDIATION_REJECTION

    @pytest.mark.asyncio
    async def test_emergency_sequence_executed(self, handler):
        """비상 시퀀스 실행 (풀업 → 중단 → RTL → 비콘 → 플러시)"""
        vehicle_state = Mock()
        import numpy as np
        vehicle_state.position = np.array([0.0, 0.0, -30.0])
        vehicle_state.velocity = np.array([8.0, 0.0, 0.0])
        handler.dive_controller.current_vehicle_state = vehicle_state
        handler.dive_controller.fsm.get_state.return_value.name = "DIVE_EXECUTE"
        
        # FSM 클래스에 IDLE 속성 추가
        handler.dive_controller.fsm.get_state().__class__.IDLE = "IDLE"
        
        await handler._trigger_emergency(EmergencyTriggerType.BATTERY_CRITICAL)
        
        # 풀업 명령 확인
        handler.dive_controller.fsm.set_pullup_triggered.assert_called_with(True)
        # 기만 엔진 중단 확인
        handler.deception_engine.stop.assert_called()
        # RTL 모드 확인
        handler.mavlink_bridge.send_set_mode.assert_called_with(6)
        # 비상 비콘 확인
        handler.silvus_manager.send_emergency_stop.assert_called()
        # 로그 플러시 확인
        handler.logger.stop.assert_called()
        handler.logger.start.assert_called()

    @pytest.mark.asyncio
    async def test_manual_cancel_only(self, handler, mock_vehicle_state):
        """수동 해제만 가능"""
        handler.dive_controller.current_vehicle_state = mock_vehicle_state
        
        # 비상 활성화
        await handler._trigger_emergency(EmergencyTriggerType.BATTERY_CRITICAL)
        assert handler.state == EmergencyState.ACTIVE
        
        # 수동 해제
        result = await handler.manual_cancel("TEST_CANCEL")
        assert result is True
        assert handler.state == EmergencyState.NORMAL

    @pytest.mark.asyncio
    async def test_manual_cancel_rejected_when_not_active(self, handler):
        """비상 상태 아닐 때 해제 거부"""
        result = await handler.manual_cancel("TEST_CANCEL")
        assert result is False
        assert handler.state == EmergencyState.NORMAL

    @pytest.mark.asyncio
    async def test_trigger_check_only_once(self, handler, mock_quality):
        """이미 비상 상태면 추가 트리거 무시"""
        handler.silvus_manager.link_monitor.get_current_quality.return_value = mock_quality
        
        await handler._check_triggers()
        first_trigger = handler.active_trigger
        
        # 다시 체크 - 무시되어야 함
        await handler._check_triggers()
        assert handler.active_trigger == first_trigger

    def test_update_llm_status(self, handler):
        """LLM 상태 업데이트"""
        handler.update_llm_status(timeout_count=3, fallback_active=True)
        assert handler._llm_timeout_count == 3
        assert handler._fallback_active is True

    def test_update_mediation_status(self, handler):
        """중재자 상태 업데이트"""
        handler.update_mediation_status(rejected_count=2, last_p0_violation=True)
        assert handler._mediation_rejected_count == 2
        assert handler._last_rejection_p0 is True

    def test_get_status(self, handler):
        """상태 조회"""
        status = handler.get_status()
        assert 'state' in status
        assert 'active_trigger' in status
        assert status['state'] == 'NORMAL'


class TestEmergencyState:
    """EmergencyState 열거형 테스트"""

    def test_state_values(self):
        assert EmergencyState.NORMAL.value == "NORMAL"
        assert EmergencyState.ARMED.value == "ARMED"
        assert EmergencyState.EXECUTING.value == "EXECUTING"
        assert EmergencyState.ACTIVE.value == "ACTIVE"
        assert EmergencyState.CANCELLED.value == "CANCELLED"


class TestEmergencyTriggerType:
    """EmergencyTriggerType 열거형 테스트"""

    def test_trigger_values(self):
        assert EmergencyTriggerType.LINK_LOSS.value == "LINK_LOSS"
        assert EmergencyTriggerType.BATTERY_CRITICAL.value == "BATTERY_CRITICAL"
        assert EmergencyTriggerType.TERRAIN_COLLISION.value == "TERRAIN_COLLISION"
        assert EmergencyTriggerType.LLM_FAILURE.value == "LLM_FAILURE"
        assert EmergencyTriggerType.MEDIATION_REJECTION.value == "MEDIATION_REJECTION"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])