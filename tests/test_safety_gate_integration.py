"""SafetyGateIntegrator의 Phase 4/5/8 동기화 Mock 테스트."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import numpy as np
import pytest

from deception.models import DeceptionCommand, DeceptionPattern, LinkQuality
from dive.trajectory.models import DiveTrajectory, VehicleState
from integration.safety_gate_integration import SafetyGateIntegrator


@pytest.fixture
def gate():
    gate = SafetyGateIntegrator()
    gate.logger = Mock()
    gate.risk_analyzer = Mock(wraps=gate.risk_analyzer)
    gate.risk_analyzer.update_input = Mock()
    gate.risk_analyzer._consecutive_timeouts = 0
    gate.risk_mediator = Mock(wraps=gate.risk_mediator)
    gate.risk_mediator.submit_command = Mock()
    gate.ltl_checker.check_step = Mock(return_value=[])
    gate._publish_gate_status = AsyncMock()
    return gate


def make_vehicle():
    return VehicleState(
        position=np.array([1.0, 2.0, -30.0]), velocity=np.array([5.0, 0.0, 2.0]),
        attitude=np.zeros(3), angular_velocity=np.zeros(3), timestamp=10.0,
        battery_pct=75.0,
    )


def make_dive_controller():
    return SimpleNamespace(
        current_vehicle_state=make_vehicle(),
        current_traj=SimpleNamespace(points=[1]),
    )


def make_deception_engine():
    return SimpleNamespace(
        active_command=DeceptionCommand(pattern=DeceptionPattern.SPIRAL_DIVE, sequence_id=7)
    )


@pytest.mark.asyncio
async def test_collect_syncs_phase_4_5_8_and_silvus(gate):
    gate.dive_controller = make_dive_controller()
    gate.deception_engine = make_deception_engine()
    gate.threat_engine = SimpleNamespace(get_latest_assessment=Mock(return_value=None))
    gate.apf_vo_core = Mock()
    gate.silvus_manager = SimpleNamespace(
        link_monitor=SimpleNamespace(get_current_quality=Mock(return_value=LinkQuality(
            rssi_dbm=-45.0, per_pct=2.0, is_healthy=True
        )))
    )

    await gate._collect_and_sync()

    gate.risk_analyzer.update_input.assert_called_once()
    gate.risk_mediator.submit_command.assert_any_call(
        priority=1, source="DiveController", command_type="trajectory",
        params={"trajectory": "active"}, command_id=pytest.approx(
            gate.risk_mediator.submit_command.call_args_list[0].kwargs["command_id"]
        )
    )
    assert gate.stats["dive_syncs"] == 1
    assert gate.stats["deception_syncs"] == 2
    assert gate.stats["apfvo_syncs"] == 1
    assert gate.stats["silvus_syncs"] == 1


@pytest.mark.asyncio
async def test_collect_without_external_systems_is_safe(gate):
    await gate._collect_and_sync()
    gate.risk_analyzer.update_input.assert_not_called()
    assert gate.stats["sync_cycles"] == 1


def test_vehicle_state_conversion_marks_link_and_battery_risk(gate):
    state = make_vehicle()
    state.battery_pct = 10.0
    system = gate._vehicle_state_to_system_state(
        state, None, None, {"status": "CRITICAL"}, LinkQuality(per_pct=95.0, rssi_dbm=-100.0)
    )
    assert system.collision_imminent is True
    assert system.link_lost is True
    assert system.battery_critical is True


def test_external_system_injection_updates_emergency_dependencies(gate):
    dive = Mock()
    deception = Mock()
    silvus = Mock(mavlink_bridge=Mock())
    gate.set_external_systems(dive_controller=dive, deception_engine=deception,
                              silvus_manager=silvus, apf_vo_core=Mock())
    assert gate.dive_controller is dive
    assert gate.deception_engine is deception
    assert gate.silvus_manager is silvus
    assert gate.emergency_handler.dive_controller is dive


def test_status_contains_component_statistics(gate):
    status = gate.get_status()
    assert status["running"] is False
    assert "gate_status" in status
    assert "risk_analyzer" in status
    assert "risk_mediator" in status
    assert "stats" in status
