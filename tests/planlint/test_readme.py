"""Example-based tests for README figures, links, SVG rules and tokens (task 3.3).

Property tests belong to task 3.4.
"""

# ruff: noqa: RUF001  (README fixtures use full-width CJK punctuation)
# ruff: noqa: RUF001
from __future__ import annotations

import json

from tools.planlint.finding import Finding
from tools.planlint.links import check_language_switch, check_links
from tools.planlint.readme import (
    EXPECTED_FIGURES,
    check_figures_against_sources,
    check_readme_figures,
    extract_figures,
    source_figures,
)
from tools.planlint.svg import check_svg
from tools.planlint.tokens import check_tokens, parse_css_root, parse_design_tokens

EN = (
    "Four query passes returned **35 deduplicated candidate records**. "
    "**9 studies** (4 on child/adolescent assessment, 5 on AI clinical documentation). "
    "**2 original synthetic cases**. **3 paired variants**."
)
ZH_HANT = (
    "四次查詢共回傳 **35 筆去重候選紀錄**。**9 項研究**（4 項兒童／青少年評估、5 項 AI 臨床文書）。"
    "**2 例原創合成個案**。**3 組配對變體**。"
)
ZH_HANS = (
    "四次查询共返回 **35 条去重候选记录**。**9 项研究**（4 项儿童／青少年评估、5 项 AI 临床文书）。"
    "**2 例原创合成个案**。**3 组配对变体**。"
)


def rules(findings: list[Finding]) -> list[str]:
    return [f.rule for f in findings]


def test_extract_figures_in_all_three_languages() -> None:
    for text in (EN, ZH_HANT, ZH_HANS):
        assert extract_figures(text) == EXPECTED_FIGURES


def test_figures_agree() -> None:
    texts = {"README.md": ZH_HANT, "README.zh-CN.md": ZH_HANS, "README.en.md": EN}
    assert check_readme_figures(texts) == []


def test_figure_differing_between_files_is_reported() -> None:
    texts = {
        "README.md": ZH_HANT,
        "README.zh-CN.md": ZH_HANS,
        "README.en.md": EN.replace("35", "36"),
    }
    found = check_readme_figures(texts)
    assert sorted(rules(found)) == ["readme-figure-disagree", "readme-figure-expected"]
    assert {f.key for f in found} == {"deduped"}


def test_missing_figure_is_reported() -> None:
    found = check_readme_figures({"README.en.md": "nothing here"})
    assert set(rules(found)) == {"readme-figure-missing"}
    assert len(found) == len(EXPECTED_FIGURES)


def test_source_figures_and_comparison() -> None:
    ledger = json.dumps({"query_runs": [{}, {}, {}, {}], "unique_records": 35})
    sources = source_figures(
        ledger,
        json.dumps({"cases": [1, 2]}),
        json.dumps({"variants": [1, 2, 3]}),
        "| A1. x |\n| A2. x |\n| A3. x |\n| A4. x |\n",
        "".join(f"| D{i} | x |\n" for i in range(1, 6)),
    )
    assert sources == EXPECTED_FIGURES
    assert check_figures_against_sources(EXPECTED_FIGURES, sources) == []
    broken = check_figures_against_sources(EXPECTED_FIGURES, {**sources, "cases": 3})
    assert [f.key for f in broken] == ["cases"]


# --- links ---------------------------------------------------------------

FILES = {"assets/readme/hero.svg", "docs/adr", "docs/a b.md", "README.en.md"}


def exists(rel: str) -> bool:
    return rel in FILES


def test_links_that_resolve_pass() -> None:
    text = (
        '<img src="./assets/readme/hero.svg" alt="x">\n'
        "[adr](docs/adr/) [sp](docs/a%20b.md#top) [en](README.en.md)\n"
        "[web](https://example.com/x) [anchor](#top) [mail](mailto:a@b.c)\n"
    )
    assert check_links(text, "README.md", exists) == []


def test_broken_link_and_img_src_are_reported_with_line() -> None:
    text = '[a](docs/missing.md)\n<img src="assets/none.svg">\n'
    found = check_links(text, "README.md", exists)
    assert [(f.line, f.rule) for f in found] == [(1, "link-broken"), (2, "link-broken")]


def test_links_resolve_relative_to_the_document() -> None:
    assert check_links("[x](../README.en.md)", "docs/x.md", exists) == []
    found = check_links("[x](../../etc)", "docs/x.md", exists)
    assert rules(found) == ["link-escapes-root"]


def test_links_in_code_are_ignored() -> None:
    text = "`[a](nope.md)`\n```\n[b](nope.md)\n```\n"
    assert check_links(text, "README.md", exists) == []


def test_language_switch_links_required() -> None:
    names = ["README.md", "README.zh-CN.md", "README.en.md"]
    texts = {
        "README.md": "[简体中文](README.zh-CN.md) | [English](README.en.md)",
        "README.zh-CN.md": "[English](README.en.md)",
    }
    found = check_language_switch(texts, names)
    assert [(f.path, f.key) for f in found] == [("README.zh-CN.md", "README.md")]


# --- svg -----------------------------------------------------------------

GOOD_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
    '<title>t</title><rect rx="2" width="5" height="5"/></svg>'
)


def test_good_svg_passes_and_xmlns_is_not_a_network_reference() -> None:
    assert check_svg(GOOD_SVG, "a.svg") == []


def test_svg_missing_required_parts() -> None:
    found = check_svg('<svg xmlns="http://www.w3.org/2000/svg"><rect/></svg>', "a.svg")
    assert rules(found) == ["svg-viewbox", "svg-rx", "svg-title"]


def test_svg_forbidden_content() -> None:
    cases = {
        "<script>x</script>": "svg-script",
        "<foreignObject/>": "svg-foreign-object",
        '<image href="https://a.test/x.png"/>': "svg-external",
        "<style>@import url(a.css);</style>": "svg-external",
        "<style>@font-face{src:url(f.woff)}</style>": "svg-external",
        '<image href="img.png"/>': "svg-external",
    }
    for extra, rule in cases.items():
        found = check_svg(GOOD_SVG.replace("</svg>", extra + "</svg>"), "a.svg")
        assert rule in rules(found), extra


def test_svg_internal_fragment_href_is_allowed() -> None:
    svg = GOOD_SVG.replace("</svg>", '<use href="#a"/></svg>')
    assert check_svg(svg, "a.svg") == []


# --- tokens --------------------------------------------------------------

DESIGN = """\
| Token | Hex | Role |
| --- | --- | --- |
| `--paper` | `#FFFFFF` | surface |
| `--ink2` / `--muted` | `#666666` | text |
| `--ok` / `--ok-bg` | `#00753D` / `#F1FAF3` | ok |
| `--glass-blur` | `blur(18px) saturate(165%)` | blur |
"""

CSS = """\
/* comment */
:root {
  --paper: #ffffff;
  --ink2: #666666;
  --muted: var(--ink2);
  --ok: #00753D;
  --ok-bg: #F1FAF3;
  --glass-blur: blur(18px)  saturate(165%);
}
@media (prefers-reduced-transparency: reduce) {
  :root { --paper: #000000; }
}
"""


def test_design_table_parsing_pairs_names_and_values() -> None:
    tokens, unparsed = parse_design_tokens(DESIGN)
    assert unparsed == []
    assert {k: v[0] for k, v in tokens.items()} == {
        "--paper": "#ffffff",
        "--ink2": "#666666",
        "--muted": "#666666",
        "--ok": "#00753d",
        "--ok-bg": "#f1faf3",
        "--glass-blur": "blur(18px) saturate(165%)",
    }


def test_css_root_ignores_media_override_and_resolves_var() -> None:
    css = parse_css_root(CSS)
    assert css["--paper"][0] == "#ffffff"
    assert css["--muted"][0] == "#666666"


def test_matching_tokens_pass() -> None:
    assert check_tokens(DESIGN, CSS) == []


def test_token_mismatch_and_missing_are_reported() -> None:
    css = CSS.replace("#00753D", "#00753E").replace("  --ok-bg: #F1FAF3;\n", "")
    found = check_tokens(DESIGN, css, "DESIGN.md", "tokens.css")
    assert sorted((f.rule, f.key) for f in found) == [
        ("token-mismatch", "--ok"),
        ("token-missing", "--ok-bg"),
    ]


def test_unpairable_design_row_is_reported() -> None:
    row = "| `--a` / `--b` / `--c` | `#111` / `#222` | x |"
    assert rules(check_tokens(row, ":root{--a:#111}")) == ["token-unparsed"]
