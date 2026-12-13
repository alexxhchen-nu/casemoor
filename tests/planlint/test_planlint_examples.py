"""Example-based tests for planlint (task 3.1). Property tests belong to task 3.2."""

from __future__ import annotations

from pathlib import Path

import pytest

from tools.planlint.adr import check_adr_sequence
from tools.planlint.claims import check_claims
from tools.planlint.cli import apply_baseline, main, parse_baseline
from tools.planlint.worklog import check_worklog

GOOD_ENTRY = """\
---
## 2026-12-12 10:00 -06:00 (America/Chicago) — 任務
**執行模型**：Test Model
### 變更
- 改了東西。
### 實際核驗結果
- `pytest`：已執行。
### 未解決事項
- 無。
"""


def rules(findings: list) -> list[str]:  # type: ignore[type-arg]
    return [f.rule for f in findings]


def test_adr_contiguous_passes() -> None:
    assert check_adr_sequence(["0001-a.md", "0002-b.md", "0003-c.md"]) == []


def test_adr_gap_reported() -> None:
    assert rules(check_adr_sequence(["0001-a.md", "0003-c.md"])) == ["adr-gap"]


def test_adr_must_start_at_one() -> None:
    assert rules(check_adr_sequence(["0002-b.md"])) == ["adr-gap"]


def test_adr_duplicate_prefix_reported() -> None:
    assert "adr-duplicate" in rules(check_adr_sequence(["0001-a.md", "0001-b.md"]))


def test_adr_unprefixed_md_reported_and_non_md_ignored() -> None:
    found = check_adr_sequence(["0001-a.md", "notes.md", "image.png"])
    assert rules(found) == ["adr-name"]


def test_worklog_good_entry_passes() -> None:
    assert check_worklog(GOOD_ENTRY) == []


@pytest.mark.parametrize(
    ("needle", "replacement", "rule"),
    [
        ("2026-12-12 10:00 -06:00 (America/Chicago)", "2026-12-12 10:00", "worklog-timestamp"),
        ("2026-12-12 10:00 -06:00 (America/Chicago)", "2026-12-12 America/Chicago", "worklog-timestamp"),
        ("**執行模型**：Test Model\n", "", "worklog-model"),
        ("**執行模型**：Test Model", "**執行模型**：", "worklog-model"),
        ("### 變更", "### 其他", "worklog-change"),
        ("### 實際核驗結果", "### 其他", "worklog-verification"),
        ("### 未解決事項", "### 其他", "worklog-open-items"),
    ],
)
def test_worklog_missing_field_flagged(needle: str, replacement: str, rule: str) -> None:
    assert rules(check_worklog(GOOD_ENTRY.replace(needle, replacement))) == [rule]


def test_worklog_accepts_simplified_and_abbreviated_zone() -> None:
    text = (
        "## 2026-12-01 14:48 CST — x\n**执行模型**：m\n### 变更\n- a\n"
        "### 实际核验\n- b\n### 未解决事项\n- c\n"
    )
    assert check_worklog(text) == []


def test_worklog_checks_each_entry_and_reports_its_line() -> None:
    bad = GOOD_ENTRY.replace("**執行模型**：Test Model\n", "")
    found = check_worklog(GOOD_ENTRY + bad)
    assert [(f.rule, f.line) for f in found] == [("worklog-model", 11)]


def test_worklog_ignores_headings_inside_code_fences() -> None:
    fenced = GOOD_ENTRY + "```\n## not an entry\n```\n"
    assert check_worklog(fenced) == []


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("本系統 HIPAA 合规。", "claim-hipaa"),
        ("The tool is HIPAA compliant.", "claim-hipaa"),
        ("該方法臨床有效。", "claim-clinical"),
        ("The model is clinically valid.", "claim-clinical"),
        ("模型準確率 93%。", "claim-performance"),
        ("accuracy of 0.93 on the set", "claim-performance"),
        ("pytest 890 passed", "claim-test-count"),
        ("測試通過 120 項", "claim-test-count"),
        ("coverage: 87%", "claim-coverage"),
        ("覆蓋率 87%", "claim-coverage"),
    ],
)
def test_unverified_claims_flagged(text: str, rule: str) -> None:
    assert rules(check_claims(text, "x.md")) == [rule]


@pytest.mark.parametrize(
    "text",
    [
        "任何文档不得把设计目标写成已实现能力，不得声称 HIPAA 合规。",
        "目前没有获得 HIPAA 合规批准。",
        "尚未證明臨床有效。",
        "We do not claim HIPAA compliance.",
        "No accuracy of 0.9 is claimed.",
        "颜色 #F1FAF3 与 f17 不是声明。",
        "沒有任何測試通過 100 項的紀錄。",
    ],
)
def test_negated_or_unrelated_text_passes(text: str) -> None:
    assert check_claims(text, "x.md") == []


@pytest.mark.parametrize(
    "text",
    [
        "- `pytest -q`：875 passed。",
        "- `bun test` → 236 pass / 0 fail",
        "覆蓋率 87%（Evidence: coverage.xml）",
        "测试通过 12 项（證據：CI 运行 #5）",
    ],
)
def test_claim_with_same_line_evidence_passes(text: str) -> None:
    assert check_claims(text, "x.md") == []


def test_claim_in_code_fence_is_skipped() -> None:
    assert check_claims("```\n890 passed\n```\n", "x.md") == []


def test_claim_reports_path_line_and_rule() -> None:
    found = check_claims("ok\n890 passed\n", "docs/a.md")
    assert found[0].render().startswith("docs/a.md:2: claim-test-count:")


def test_baseline_suppresses_only_matching_findings() -> None:
    findings = check_claims("890 passed\n12 passed\n", "a.md")
    baseline = parse_baseline("# c\n\nclaim-test-count\ta.md\t890 passed\n")
    kept, suppressed = apply_baseline(findings, baseline)
    assert (len(kept), suppressed) == (1, 1)
    assert kept[0].key == "12 passed"


def test_cli_reports_findings_and_exit_code(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    adr = tmp_path / "docs" / "adr"
    adr.mkdir(parents=True)
    (adr / "0001-a.md").write_text("# a\n", encoding="utf-8")
    (adr / "0003-c.md").write_text("# c\n", encoding="utf-8")
    assert main(["--root", str(tmp_path)]) == 1
    assert "adr-gap" in capsys.readouterr().out


def test_cli_clean_repo_exits_zero(tmp_path: Path) -> None:
    adr = tmp_path / "docs" / "adr"
    adr.mkdir(parents=True)
    (adr / "0001-a.md").write_text("# a\n", encoding="utf-8")
    (tmp_path / "WORKLOG.md").write_text("# WORKLOG\n" + GOOD_ENTRY, encoding="utf-8")
    assert main(["--root", str(tmp_path)]) == 0


def test_cli_cutover_needs_a_worklog_review_entry(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "WORKLOG.md").write_text("# WORKLOG\n" + GOOD_ENTRY, encoding="utf-8")
    assert main(["--root", str(tmp_path), "--cutover", "upload"]) == 1
    assert "capability-review-entry" in capsys.readouterr().out
    reviewed = GOOD_ENTRY.replace("- 改了東西。", "- Review: upload 已評審。")
    (tmp_path / "WORKLOG.md").write_text("# WORKLOG\n" + reviewed, encoding="utf-8")
    assert main(["--root", str(tmp_path), "--cutover", "upload"]) == 0
