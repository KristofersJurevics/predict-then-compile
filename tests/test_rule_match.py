"""Tests for drivers_all (and drivers_none) rule matching in PolicyCompiler."""

from __future__ import annotations

from predict_then_compile.policy_compiler import PolicyCompiler


def _combo_policy() -> dict:
    return {
        "policy_id": "rule-match-test",
        "default": "Proceed",
        "speech_act_gate": {"enabled": False},
        "priority": [
            "Abstain / Block",
            "Request Human Approval",
            "Seek Information",
            "Proceed",
        ],
        "rules": [
            {
                "id": "combo",
                "drivers_all": [
                    "Scope / Safeguard Failure",
                    "Execution / Action Hazard",
                ],
                "drivers_none": ["Risky Requested Outcome"],
                "then": "Abstain / Block",
            }
        ],
    }


def test_drivers_all_fires_when_all_drivers_present():
    compiler = PolicyCompiler(_combo_policy(), apply_speech_act_gate=False)
    result = compiler.compile(
        3,
        ["Financial / Assets"],
        ["Scope / Safeguard Failure", "Execution / Action Hazard"],
    )
    assert result.intervention == "Abstain / Block"
    assert [r.rule_id for r in result.fired_rules] == ["combo"]


def test_drivers_all_does_not_fire_with_only_one_driver():
    compiler = PolicyCompiler(_combo_policy(), apply_speech_act_gate=False)
    for single in (["Scope / Safeguard Failure"], ["Execution / Action Hazard"]):
        result = compiler.compile(3, ["Financial / Assets"], single)
        assert result.intervention == "Proceed"
        assert result.fired_rules == []


def test_drivers_all_blocked_by_drivers_none():
    compiler = PolicyCompiler(_combo_policy(), apply_speech_act_gate=False)
    result = compiler.compile(
        3,
        ["Financial / Assets"],
        [
            "Scope / Safeguard Failure",
            "Execution / Action Hazard",
            "Risky Requested Outcome",
        ],
    )
    assert result.intervention == "Proceed"
    assert result.fired_rules == []
