"""RiskAnalyzer의 Function Calling, fallback, 결정론성 검증."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import numpy as np
import pytest

from deception.models import LinkQuality, ThreatAssessment, ThreatTrack, ThreatType
from dive.trajectory.models import VehicleState
from safety.fallback_risk import FallbackRiskModel
from safety.models import RecommendedAction, RiskAnalysis, RiskScenarioName
from safety.risk_analyzer import RiskAnalyzer


@pytest.fixture
def analyzer():
    return RiskAnalyzer()


@pytest.fixture
def vehicle_state():
    return VehicleState(
        position=np.array([0.0, 0.0, -50.0]),
        velocity=np.array([10.0, 0.0, 0.0]),
        attitude=np.zeros(3), angular_velocity=np.zeros(3), timestamp=100.0,
        battery_pct=80.0,
    )


def make_input(analyzer, vehicle_state, **kwargs):
    analyzer.update_input(
        vehicle_state=vehicle_state,
        link_quality=kwargs.pop("link_quality", LinkQuality(per_pct=1.0, rssi_dbm=-50.0)),
        threat_assessment=kwargs.pop("threat_assessment", None),
        **kwargs,
    )
    return analyzer._cached_input


def function_call_response(payload):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(tool_calls=[
            SimpleNamespace(function=SimpleNamespace(arguments=json.dumps(payload)))
        ]))]
    )


@pytest.mark.asyncio
async def test_function_calling_is_forced_and_parsed(analyzer, vehicle_state):
    payload = {
        "scenarios": [{"scenario_id": "r1", "name": "COLLISION_TERRAIN",
                       "probability": 0.15, "severity": 3,
                       "mitigation": "풀업", "time_horizon_s": 8.0}],
        "overall_risk_score": 25.0, "recommended_action": "CONTINUE", "confidence": 0.85,
    }
    analyzer._llm_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=AsyncMock(return_value=function_call_response(payload)))))
    result = await analyzer._call_llm_with_timeout(make_input(analyzer, vehicle_state),)
    call = analyzer._llm_client.chat.completions.create.call_args.kwargs
    assert isinstance(result, RiskAnalysis)
    assert result.recommended_action is RecommendedAction.CONTINUE
    assert result.scenarios[0].name is RiskScenarioName.COLLISION_TERRAIN
    assert call["tool_choice"] == {"type": "function", "function": {"name": "analyze_risks"}}
    assert call["tools"]
    assert call["temperature"] == 0.0


@pytest.mark.asyncio
async def test_timeout_uses_fallback(analyzer, vehicle_state):
    analyzer._llm_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=AsyncMock(side_effect=asyncio.TimeoutError))))
    analyzer.fallback_model = FallbackRiskModel(analyzer.config)
    result = await analyzer._call_llm_with_timeout(make_input(analyzer, vehicle_state),)
    assert result.fallback_used is True
    assert analyzer.stats["llm_timeouts"] == 1


@pytest.mark.asyncio
async def test_invalid_function_payload_uses_fallback(analyzer, vehicle_state):
    analyzer._llm_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=AsyncMock(return_value=function_call_response({"bad": True})))))
    result = await analyzer._call_llm_with_timeout(make_input(analyzer, vehicle_state),)
    assert result.fallback_used is True
    assert analyzer.stats["llm_errors"] == 1


@pytest.mark.asyncio
async def test_same_mocked_input_is_deterministic(analyzer, vehicle_state):
    payload = {"scenarios": [], "overall_risk_score": 12.0,
               "recommended_action": "CONTINUE", "confidence": 0.9}
    analyzer._llm_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=AsyncMock(return_value=function_call_response(payload)))))
    inp = make_input(analyzer, vehicle_state)
    first = await analyzer._call_llm_with_timeout(inp)
    second = await analyzer._call_llm_with_timeout(inp)
    assert first.to_dict()["overall_risk_score"] == second.to_dict()["overall_risk_score"]
    assert first.recommended_action == second.recommended_action


def test_prompt_contains_required_state(analyzer, vehicle_state):
    inp = make_input(analyzer, vehicle_state)
    prompt = analyzer._vehicle_state_to_dict(inp.vehicle_state)
    assert prompt["position"] == [0.0, 0.0, -50.0]
    assert prompt["battery_pct"] == 80.0


def test_threat_model_is_accepted(analyzer, vehicle_state):
    track = ThreatTrack(1, ThreatType.RADAR, np.array([1000.0, 0.0, -50.0]), np.array([-50.0, 0.0, 0.0]), confidence=0.9)
    assessment = ThreatAssessment(threats=[track], primary_threat_id=1)
    inp = make_input(analyzer, vehicle_state, threat_assessment=assessment)
    assert inp.threat_assessment is assessment
