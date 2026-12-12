"""Example tests for the capability router (R1.2-R1.5)."""

from __future__ import annotations

from psychtool_next.application.capability_router import (
    INVALID_SETTING,
    NO_PARITY_RESULT,
    CapabilityRouter,
    ParityCheck,
    ParityResult,
)

GREEN = ParityResult((ParityCheck("create", True), ParityCheck("upload", True)))
RED = ParityResult((ParityCheck("create", True), ParityCheck("upload", False)))


def test_new_with_green_parity_resolves_new() -> None:
    router = CapabilityRouter({"upload": "new"}, {"upload": GREEN})
    res = router.resolve("upload")
    assert res.active == "new"
    assert res.failed_checks == ()


def test_new_with_failing_parity_falls_back_and_names_check() -> None:
    router = CapabilityRouter({"upload": "new"}, {"upload": RED})
    res = router.resolve("upload")
    assert res.active == "legacy"
    assert res.failed_checks == ("upload",)
    assert "upload" in res.reason


def test_new_without_parity_result_falls_back() -> None:
    res = CapabilityRouter({"upload": "new"}).resolve("upload")
    assert res.active == "legacy"
    assert res.reason == NO_PARITY_RESULT


def test_empty_parity_result_is_not_green() -> None:
    router = CapabilityRouter({"upload": "new"}, {"upload": ParityResult(())})
    assert router.active("upload") == "legacy"


def test_legacy_setting_stays_legacy_even_when_green() -> None:
    router = CapabilityRouter({"upload": "legacy"}, {"upload": GREEN})
    assert router.active("upload") == "legacy"


def test_unconfigured_capability_is_legacy() -> None:
    assert CapabilityRouter({}).active("egress") == "legacy"


def test_invalid_setting_falls_back_to_legacy() -> None:
    res = CapabilityRouter({"upload": "NEW"}, {"upload": GREEN}).resolve("upload")
    assert res.active == "legacy"
    assert res.reason == INVALID_SETTING


def test_capabilities_resolve_independently() -> None:
    router = CapabilityRouter(
        {"upload": "new", "egress": "new"}, {"upload": GREEN, "egress": RED}
    )
    assert router.active("upload") == "new"
    assert router.active("egress") == "legacy"


def test_latest_parity_result_replaces_earlier_one() -> None:
    router = CapabilityRouter({"upload": "new"}, {"upload": GREEN})
    router.record_parity("upload", RED)
    assert router.active("upload") == "legacy"
    router.record_parity("upload", GREEN)
    assert router.active("upload") == "new"


def test_resolve_all_covers_every_configured_capability() -> None:
    router = CapabilityRouter({"a": "new", "b": "legacy"}, {"a": GREEN})
    assert {k: v.active for k, v in router.resolve_all().items()} == {
        "a": "new",
        "b": "legacy",
    }
