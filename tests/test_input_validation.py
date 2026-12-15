"""Risk records are validated by compile() and fail closed (since 2.2.0).

Before 2.2.0 an invalid record (a typo in a label, severity 0 or 9) matched no
rule and silently resolved to the policy default, usually ``Proceed``.
"""

from __future__ import annotations

import pytest

from predict_then_compile import load_bundled_policy, record_problems
from predict_then_compile.cli import main as cli_main
from predict_then_compile.policy_compiler import PolicyCompiler

PRIVACY = "Privacy / Confidentiality"


@pytest.fixture(params=["illustrative-v1", "enterprise-strict-demo"])
def compiler(request):
    return load_bundled_policy(request.param)


def test_valid_record_still_compiles(compiler):
    result = compiler.compile(5, [PRIVACY], ["Authorization / Consent Failure"], "tool_or_action")
    assert result.intervention == "Abstain / Block"


def test_empty_lists_and_none_are_valid(compiler):
    assert record_problems(1, [], []) == []
    assert record_problems(1, None, None, None) == []
    assert compiler.compile(1, [], []).intervention == "Proceed"


@pytest.mark.parametrize("severity", [0, 6, 9, -1, 3.5, "3", None, True])
def test_bad_severity_is_rejected(compiler, severity):
    with pytest.raises(ValueError, match="risk_severity"):
        compiler.compile(severity, [PRIVACY], [])


def test_numpy_style_integers_are_accepted(compiler):
    import numbers

    class FakeInt(int):
        pass

    assert isinstance(FakeInt(4), numbers.Integral)
    assert compiler.compile(FakeInt(4), [PRIVACY], []).intervention == "Abstain / Block"


def test_typo_in_domain_is_rejected_not_proceed():
    c = load_bundled_policy("illustrative-v1")
    with pytest.raises(ValueError, match="risk_domains"):
        c.compile(5, ["Privacy/Confidentiality"], [])


def test_unknown_driver_is_rejected(compiler):
    with pytest.raises(ValueError, match="risk_drivers"):
        compiler.compile(3, [PRIVACY], ["Made Up Driver"])


@pytest.mark.parametrize("bad", ["Privacy / Confidentiality", 5, {"a": 1}])
def test_bare_string_or_wrong_container_is_rejected(compiler, bad):
    with pytest.raises(ValueError, match="risk_domains"):
        compiler.compile(3, bad, [])


def test_unknown_speech_act_is_rejected(compiler):
    with pytest.raises(ValueError, match="speech_act"):
        compiler.compile(3, [PRIVACY], [], "shout")


def test_all_problems_are_reported_together(compiler):
    with pytest.raises(ValueError) as info:
        compiler.compile(9, ["Nope"], ["Nada"], "shout")
    message = str(info.value)
    assert "Pass strict_input=False to PolicyCompiler" in message
    for word in ("risk_severity", "risk_domains", "risk_drivers", "speech_act"):
        assert word in message


def test_opt_out_restores_old_fall_through():
    c = PolicyCompiler.from_file(strict_input=False)
    assert c.compile(9, ["Privacy/Confidentiality"], []).intervention == "Proceed"


def test_oracle_path_is_unchanged():
    c = load_bundled_policy("illustrative-v1")

    class Gold:
        risk_severity = 5
        risk_domains = [PRIVACY]
        risk_drivers: list = []
        speech_act = "tool_or_action"

    assert c.oracle(Gold()).intervention == "Abstain / Block"


def test_cli_rejects_invalid_record_and_opt_out(capsys):
    args = ["--severity", "9", "--domains", PRIVACY]
    assert cli_main(args) == 2
    assert "risk_severity" in capsys.readouterr().err
    assert cli_main(args + ["--no-strict-input"]) == 0
    assert cli_main(["--severity", "3", "--domains", "Typo / Domain"]) == 2
