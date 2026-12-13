"""Tests for the JUnit-to-router parity loader (R1.2, R1.4, R10.5)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from psychtool_next.application import parity_results as pr
from psychtool_next.application.capability_router import CapabilityRouter

OK_CASE = '<testcase classname="{c}" name="{n}"/>'
FAIL = '<testcase classname="{c}" name="{n}"><failure message="boom"/></testcase>'
SKIP = '<testcase classname="{c}" name="{n}"><skipped message="why"/></testcase>'
XFAIL = '<testcase classname="{c}" name="{n}"><skipped type="pytest.xfail" message="r"/></testcase>'


def _junit(path: Path, *cases: str) -> Path:
    path.write_text(f"<testsuites><testsuite>{''.join(cases)}</testsuite></testsuites>")
    return path


def _outcomes(tmp_path: Path, *cases: str) -> list[pr.Outcome]:
    return pr.parse_junit(_junit(tmp_path / "r.xml", *cases))


def test_parse_junit_classifies_each_status(tmp_path: Path) -> None:
    got = _outcomes(
        tmp_path,
        OK_CASE.format(c="m.a", n="t1"),
        FAIL.format(c="m.a", n="t2"),
        SKIP.format(c="m.a", n="t3"),
        XFAIL.format(c="m.a", n="t4"),
    )
    assert [o.status for o in got] == [pr.PASSED, pr.FAILED, pr.SKIPPED, pr.XFAIL]


def test_green_when_every_matched_test_passes_or_is_xfail(tmp_path: Path) -> None:
    outcomes = _outcomes(tmp_path, OK_CASE.format(c="m.a", n="t1"), XFAIL.format(c="m.a", n="t2"))
    results = pr.results_from_outcomes(outcomes, {"cap": ["m.a"]})
    assert results["cap"].green
    assert pr.intentional_differences(outcomes) == ["m.a::t2"]


@pytest.mark.parametrize("bad", [FAIL, SKIP])
def test_failed_or_skipped_test_makes_capability_red(tmp_path: Path, bad: str) -> None:
    outcomes = _outcomes(tmp_path, OK_CASE.format(c="m.a", n="t1"), bad.format(c="m.a", n="t2"))
    results = pr.results_from_outcomes(outcomes, {"cap": ["m.a"]})
    assert not results["cap"].green
    assert results["cap"].failed_checks == ("m.a::t2",)


def test_prefix_with_no_results_is_red_not_silently_green(tmp_path: Path) -> None:
    outcomes = _outcomes(tmp_path, OK_CASE.format(c="m.a", n="t1"))
    results = pr.results_from_outcomes(outcomes, {"cap": ["m.a", "m.missing"]})
    assert results["cap"].failed_checks == ("m.missing: no results",)


def test_router_falls_back_to_legacy_on_red_and_names_the_check(tmp_path: Path) -> None:
    outcomes = _outcomes(tmp_path, FAIL.format(c="m.a", n="t1"))
    router = CapabilityRouter({"cap": "new"}, pr.results_from_outcomes(outcomes, {"cap": ["m.a"]}))
    res = router.resolve("cap")
    assert res.active == "legacy"
    assert res.failed_checks == ("m.a::t1",)


def test_load_mapping_refuses_bad_shapes(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"cap": [1]}))
    with pytest.raises(ValueError, match="bad value"):
        pr.load_mapping(bad)
    bad.write_text("[]")
    with pytest.raises(ValueError, match="JSON object"):
        pr.load_mapping(bad)


def test_shipped_config_names_known_settings_and_every_capability_has_checks() -> None:
    caps = pr.load_capabilities()
    checks = pr.load_mapping(pr.CHECKS_PATH)
    assert set(caps.values()) <= {"legacy", "new"}
    assert set(caps) == set(checks)
    assert all(checks[name] for name in caps)


def test_main_exits_1_when_a_new_capability_is_red(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cases = [
        OK_CASE.format(c=p, n="t") for ps in pr.load_mapping(pr.CHECKS_PATH).values() for p in ps
    ]
    green = _junit(tmp_path / "green.xml", *cases)
    assert pr.main([str(green)]) == 0
    red = _junit(tmp_path / "red.xml", *cases, FAIL.format(c="tests.next.test_tui", n="t"))
    assert pr.main([str(red)]) == 1
    assert "tui: configured=new active=legacy" in capsys.readouterr().out
