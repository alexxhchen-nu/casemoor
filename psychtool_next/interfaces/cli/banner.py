"""Startup banner (R7.2; ADR 0006). Presentation only; rich is allowed here.

Text and behaviour follow ``psychtool/banner/banner.py``: a logo, the version, a
``data_tier`` line (green for synthetic, red plus a warning for real) and a
command list. Colour is dropped by the caller for non-terminals and ``NO_COLOR``.
The command list names the commands this CLI actually has.
"""

from __future__ import annotations

from importlib import metadata
from io import StringIO
from typing import Final

from rich.console import Console

LOGO: Final = (
    "  ┌──────────────────────────────────────────────┐\n"
    "  │    psychtool                                 │\n"
    "  │    source-traceable clinical writing         │\n"
    "  └──────────────────────────────────────────────┘\n"
    "     ··· 材料 ─▶ 事实 ─▶ 带来源草稿 ─▶ 审阅 ···\n"
)
COMMANDS: Final = "case · material · claims · fields · section · egress · review · export · dash"
FALLBACK_VERSION: Final = "0.1.0"


def package_version() -> str:
    try:
        return metadata.version("psychtool")
    except metadata.PackageNotFoundError:
        return FALLBACK_VERSION


def tier_for(profile: str) -> str:
    """``real`` profile means the real data tier; every other profile is synthetic."""
    return "real" if profile == "real" else "synthetic"


def render_banner(profile: str, *, use_color: bool = True) -> str:
    real = tier_for(profile) == "real"
    if real:
        tier = "data_tier: real  —  网络调用已禁用（仅本地端点）"  # noqa: RUF001
        warn = "⚠ 真实数据档：模型流量仅限本地端点"  # noqa: RUF001
    else:
        tier = "data_tier: synthetic  —  仅虚构材料"
        warn = ""
    version = f"psychtool v{package_version()}"

    if not use_color:
        parts = [LOGO, "", version, tier]
        if warn:
            parts.append(warn)
        parts += ["", COMMANDS]
        return "\n".join(parts)

    buffer = StringIO()
    console = Console(file=buffer, force_terminal=True, color_system="standard", width=90)
    console.print("[bold cyan]" + LOGO + "[/]")
    console.print("[bold]" + version + "[/]")
    console.print("[bold red]" + tier + "[/]" if real else "[bold green]" + tier + "[/]")
    if warn:
        console.print("[red]" + warn + "[/]")
    console.print("[dim]" + COMMANDS + "[/]")
    return buffer.getvalue()
