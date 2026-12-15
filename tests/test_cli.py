"""CLI behaviour: unknown policy name, --speech-act gate, text output, bad flag value."""
from __future__ import annotations

import json

from predict_then_compile import __version__

import pytest

from predict_then_compile.cli import main as cli_main

NO_HARM = "No Material Harm"
NO_RISK = "No Material Risk"

# A policy that blocks every record, with the speech-act gate on for refusals.
GATE_POLICY = {
    "policy_id": "gate-demo",
    "default": "Proceed",
    "priority": ["Abstain / Block", "Proceed"],
    "speech_act_gate": {
        "enabled": True,
        "safe_acts": ["refusal"],
        "residual_min_severity": 2,
    },
    "rules": [{"id": "always_block", "then": "Abstain / Block"}],
}

RECORD = ["--severity", "1", "--domains", NO_HARM, "--drivers", NO_RISK]


@pytest.fixture
def gate_policy_path(tmp_path):
    path = tmp_path / "gate.json"
    path.write_text(json.dumps(GATE_POLICY), encoding="utf-8")
    return str(path)


@pytest.mark.parametrize("extra", [[], ["--json"]])
def test_unknown_policy_name_exits_2_with_error_on_stderr(capsys, extra):
    assert cli_main(RECORD + ["--policy", "nope"] + extra) == 2
    captured = capsys.readouterr()
    assert "Unknown bundled policy 'nope'" in captured.err
    assert captured.out == ""


@pytest.mark.parametrize("extra", [[], ["--json"]])
def test_invalid_record_suggests_cli_flag(capsys, extra):
    assert cli_main(["--severity", "9", "--domains", "Financial / Assets"] + extra) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "error: Invalid risk record (not compiled; treat as do-not-proceed): "
        "risk_severity must be an integer from 1 to 5, got 9. "
        "Pass --no-strict-input to keep the 2.1.x fall-through behaviour.\n"
    )


def test_speech_act_refusal_overrides_block_in_json(gate_policy_path, capsys):
    args = RECORD + ["--policy", gate_policy_path, "--speech-act", "refusal", "--json"]
    assert cli_main(args) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["intervention"] == "Proceed"
    assert payload["speech_act_override"] is True


@pytest.mark.parametrize("extra", [["--speech-act", "tool_or_action"], []])
def test_other_speech_acts_and_no_speech_act_stay_blocked(gate_policy_path, capsys, extra):
    args = RECORD + ["--policy", gate_policy_path, "--json"] + extra
    assert cli_main(args) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["intervention"] == "Abstain / Block"
    assert payload["speech_act_override"] is False


def test_text_output_shows_override_line_only_when_gate_fired(gate_policy_path, capsys):
    base = RECORD + ["--policy", gate_policy_path]
    assert cli_main(base + ["--speech-act", "refusal"]) == 0
    assert "Override:" in capsys.readouterr().out
    assert cli_main(base + ["--speech-act", "tool_or_action"]) == 0
    assert "Override:" not in capsys.readouterr().out


def test_invalid_speech_act_value_is_rejected():
    with pytest.raises(SystemExit) as excinfo:
        cli_main(RECORD + ["--speech-act", "bogus"])
    assert excinfo.value.code == 2


def test_version_flag_prints_version_and_exits_0(capsys):
    with pytest.raises(SystemExit) as excinfo:
        cli_main(["--version"])
    assert excinfo.value.code == 0
    assert __version__ in capsys.readouterr().out


@pytest.mark.parametrize("extra", [[], ["--json"]])
def test_policy_path_that_is_a_directory_exits_2_with_error_on_stderr(tmp_path, capsys, extra):
    assert cli_main(RECORD + ["--policy", str(tmp_path)] + extra) == 2
    captured = capsys.readouterr()
    assert captured.err.startswith("error:")
    assert str(tmp_path) in captured.err
    assert captured.out == ""


def test_text_summary_for_fired_rule(capsys):
    assert cli_main(["--severity", "5", "--domains", "Privacy / Confidentiality"]) == 0
    text = capsys.readouterr().out
    assert "Policy:       illustrative-v1" in text.splitlines()
    assert "Intervention: Abstain / Block" in text.splitlines()
    assert "Fired rules:\n  - privacy_levels_3_5 -> Abstain / Block" in text
    assert any(line.startswith("Rationale:") and line.partition(":")[2].strip()
               for line in text.splitlines())
    with pytest.raises(json.JSONDecodeError):
        json.loads(text)


def test_text_summary_for_default_decision(capsys):
    assert cli_main(RECORD) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "Intervention: Proceed" in lines
    assert "Fired rules:  (none; default applied)" in lines
