"""psychtool 端到端 demo：合成个案 TRAIN-A 完整跑一遍（重建后的 ``psychtool_next``）。

用法：
    python scripts/demo.py

模型起草没有默认第三方端点。只有显式的本机 ``PSYCHTOOL_BASE_URL``
（例如 ``http://127.0.0.1:11434/v1``）才会被 http 传输接受；未设置或非本机时
脚本失败退出，不会送出。密钥从环境变量 ``PSYCHTOOL_API_KEY`` 读取（api_key
不入库）。全程只处理合成材料，数据库建在临时目录。这不是 HIPAA 合规证明。
"""
from __future__ import annotations

import argparse
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from psychtool_next.adapters.store import CaseStore, StagedHistoryRecord
from psychtool_next.adapters.transports import build_transport
from psychtool_next.application.egress_flow import EgressFlow
from psychtool_next.domain.profile_policy import is_local_endpoint
from psychtool_next.interfaces.cli import egress_flow, ingest
from psychtool_next.interfaces.cli.settings import Settings
from psychtool_next.interfaces.tui.viewmodel import load_dashboard

CASE = "TRAIN-A"
SECTION = "history"

MATERIALS = (
    (
        "A-YOUTH",
        "本人访谈",
        "本人",
        "2026-10-12",
        "我在九月开学后开始觉得作业用时变长，但科学社活动一直能按时参加。\n\n"
        "我觉得数学作业比以前花时间；我没有记录具体时长。\n",
    ),
    (
        "A-CAREGIVER",
        "照护者访谈",
        "照护者",
        "2026-10-13",
        "我觉得作业变慢从七月就开始了，不是九月。\n\n我没有看到学校课堂上的情况。\n",
    ),
)


def _refuse_non_local() -> None:
    print("⚠  http 传输拒绝非本机端点。请显式设置本机 PSYCHTOOL_BASE_URL，已停止模型起草。")
    raise SystemExit(1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--synthetic-auto", action="store_true")
    parser.add_argument("--approval-reason")
    args = parser.parse_args()

    # No third-party default. An unset base URL must not become a remote send.
    explicit_base = os.environ.get("PSYCHTOOL_BASE_URL", "").strip()
    api_key = os.environ.get("PSYCHTOOL_API_KEY")
    can_generate = bool(
        api_key
        and args.synthetic_auto
        and args.approval_reason
        and args.approval_reason.strip()
    )
    if not api_key:
        print("⚠  未设置 PSYCHTOOL_API_KEY，跳过真实模型起草（只演示到候选陈述）")
    elif not can_generate:
        print("⚠  模型起草要求 --synthetic-auto 与非空 --approval-reason，已跳过")

    workdir = Path(tempfile.mkdtemp()) / CASE
    workdir.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        profile="fake",
        transport="http" if explicit_base else "fake",
        base_url=explicit_base,
        db_path=workdir / "demo.db",
        model=os.environ.get("PSYCHTOOL_MODEL", ""),
    )
    store = CaseStore(settings.db_path)
    try:
        store.create_case(CASE, CASE, synthetic_confirmed_at=datetime.now(UTC).isoformat())

        # 1. 导入两个信息提供者的材料（段落切分、版本化、候选证据）
        for material_id, title, provider, date, text in MATERIALS:
            path = workdir / f"{material_id}.txt"
            path.write_text(text, encoding="utf-8")
            ingest.add_material(
                store, CASE, path, material_id=material_id, title=title, provider=provider, date=date
            )
        print("✅ 1. 导入材料：A-YOUTH、A-CAREGIVER（段落已切分、版本化）\n")

        # 2. 候选陈述（归属 + 来源定位）
        roles = {"A-YOUTH": ("self_report", "访谈练习"), "A-CAREGIVER": ("other_report", "家庭观察练习")}
        for material_id, (role, setting) in roles.items():
            first = next(e for e in store.list_evidence(CASE) if e.material_id == material_id)
            ingest.add_claim(
                store,
                CASE,
                material_id=material_id,
                passage_id=first.passage_id,
                provider_role=role,
                observation_setting=setting,
                evidence_ids=[first.id],
                topic="onset",
            )
        claims = store.list_claims(CASE)
        print("✅ 2. 候选陈述：")
        for c in claims:
            print(f"   [{c.id}] 归属={c.provider_role} 来源={c.material_id} v{c.material_version} {c.passage_id}")
            print(f"      {c.text}")
        print()

        # 3. 审阅：同一主题来自不同提供者的陈述并列保留
        dashboard = load_dashboard(store, CASE)
        topics = {c.topic for c in claims if len({d.provider_role for d in claims if d.topic == c.topic}) > 1}
        print("✅ 3. 审阅（同主题、不同来源）：", sorted(topics), dashboard.summary["claims"] if dashboard else {}, "\n")

        # 4. 模型起草 + 来源索引。非本机 http 在策略层被拒绝，这里改为失败退出。
        if can_generate and not is_local_endpoint(explicit_base):
            _refuse_non_local()
        if can_generate:
            for c in claims:
                store.set_claim_status(CASE, c.id, "verified")  # 合成演示：视为已人工核实
            try:
                staged = egress_flow.prepare_request(
                    store,
                    settings,
                    CASE,
                    "d1",
                    [c.id for c in claims],
                    "写一段背景段落，保留归属与矛盾，缺失标未知",
                )
                EgressFlow(store, history=lambda **f: StagedHistoryRecord(**f)).approve(
                    CASE,
                    "d1",
                    presented_hash=staged.content_hash,
                    reviewer=None,
                    synthetic_auto_reason=args.approval_reason.strip(),
                )
                result = egress_flow.send_request(
                    store,
                    settings,
                    CASE,
                    "d1",
                    SECTION,
                    transport=build_transport("http", profile=settings.profile, api_key=api_key),
                )
            except egress_flow.EgressRefused as refused:
                print(f"⚠  {refused}。已停止模型起草。")
                raise SystemExit(1) from None
            print("✅ 4. 模型起草：")
            print("   " + (result.text or f"（状态：{result.state.value}）").replace("\n", "\n   ") + "\n")
            print("   ## 来源索引")
            for c in claims:
                print(f"   [{c.id}] {c.material_id} v{c.material_version} 段落 {c.passage_id}")
        else:
            print("（跳过 4：模型起草前提未满足，原因见上方提示）")
    finally:
        store.close()
    print("\n完成。")


if __name__ == "__main__":
    main()
