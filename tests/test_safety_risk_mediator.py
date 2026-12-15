"""RiskMediator 우선순위와 명령 충돌 테스트."""

import pytest
from safety.models import RiskAnalysis, RiskScenario, RiskScenarioName, RecommendedAction, SafetyViolation, SafetyViolationSeverity
from safety.risk_mediator import RiskMediator


def analysis(action=RecommendedAction.CONTINUE):
    return RiskAnalysis(
        scenarios=[RiskScenario("r1", RiskScenarioName.COLLISION_TERRAIN, 0.1, 2, "none", 5.0)],
        overall_risk_score=10.0, recommended_action=action, confidence=1.0,
        analysis_time_ms=0.1, mission_id="m",
    )


def command(cid, priority, source, params):
    return {"id": cid, "priority": priority, "source": source,
            "type": "SET_VELOCITY", "params": params, "timestamp": 1.0}


def test_priority_queues_are_collected_p0_first():
    mediator = RiskMediator()
    mediator.submit_command(2, "telemetry", "status", {}, "p2")
    mediator.submit_command(1, "deception", "pattern", {}, "p1")
    mediator.submit_command(0, "failsafe", "pullup", {}, "p0")
    items = mediator._collect_pending_commands()
    assert [x["id"] for x in items] == ["p0", "p1", "p2"]


def test_p0_is_approved_even_when_risk_is_emergency():
    mediator = RiskMediator()
    decision = mediator._make_decision(analysis(RecommendedAction.EMERGENCY), [],
                                       [command("p0", 0, "failsafe", {})])
    assert decision.approved_commands[0]["id"] == "p0"
    assert not decision.rejected_commands


def test_emergency_risk_rejects_lower_priority_commands():
    mediator = RiskMediator()
    decision = mediator._make_decision(analysis(RecommendedAction.EMERGENCY), [],
                                       [command("p1", 1, "deception", {}), command("p2", 2, "telemetry", {})])
    assert len(decision.rejected_commands) == 2
    assert decision.escalation is True


def test_opposing_velocity_vectors_are_detected_and_modified():
    mediator = RiskMediator()
    first = command("north", 1, "A", {"velocity": [10, 0, 0]})
    second = command("south", 1, "B", {"velocity": [-10, 0, 0]})
    result = mediator._check_conflicts(second, [first, second])
    assert result is not None
    assert result["conflict_source"] == "A"
    assert result["modified_params"]["velocity"] == [-5.0, 0.0, 0.0]


def test_non_vector_commands_do_not_conflict():
    mediator = RiskMediator()
    a, b = command("a", 1, "A", {}), command("b", 1, "B", {})
    assert mediator._check_conflicts(a, [a, b]) is None


def test_critical_ltl_violation_escalates_and_rejects_p1():
    mediator = RiskMediator()
    violation = SafetyViolation("P_COLLISION_FREE", "G(!collision)", 1, [], SafetyViolationSeverity.CRITICAL)
    decision = mediator._make_decision(analysis(), [violation], [command("p1", 1, "deception", {})])
    assert decision.escalation is True
    assert len(decision.rejected_commands) == 1
    assert decision.ltl_violations == [violation]


def test_decision_serializes_with_expected_fields():
    mediator = RiskMediator()
    decision = mediator._make_decision(analysis(), [], [command("p1", 1, "A", {})])
    data = decision.to_dict()
    assert "approved_commands" in data
    assert "rejected_commands" in data
    assert "ltl_violations" in data
