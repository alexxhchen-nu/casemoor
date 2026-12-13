"""Shared inputs for the domain differential tests (task 6.11, Requirement 10.2).

Synthetic fixtures from ``fixtures/`` plus a curated list of tricky inputs. No
real patient data. This module imports nothing from the legacy package.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "fixtures"

# (case_id, material_id, version, provider, [(passage_id, text)])
MaterialRow = tuple[str, str, int, str, list[tuple[str, str]]]


def fixture_materials() -> list[MaterialRow]:
    rows: list[MaterialRow] = []
    for path in sorted((FIXTURES / "case_a001" / "materials").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        rows.append(
            (
                data["case_id"],
                data["id"],
                data["version"],
                data["provider"],
                [(p["id"], p["text"]) for p in data["passages"]],
            )
        )
    background = json.loads((FIXTURES / "adolescent-background.json").read_text(encoding="utf-8"))
    for case in background["cases"]:
        for doc in case["documents"]:
            rows.append(
                (
                    case["case_id"],
                    doc["id"],
                    doc["version"],
                    doc["informant"],
                    [(p["id"], p["text"]) for p in doc["paragraphs"]],
                )
            )
    return rows


def _strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [s for item in value for s in _strings(item)]
    if isinstance(value, dict):
        return [s for item in value.values() for s in _strings(item)]
    return []


def fixture_texts() -> list[str]:
    """Every string in the three synthetic fixture sources."""
    texts = [text for row in fixture_materials() for _pid, text in row[4]]
    variants = json.loads((FIXTURES / "source-fidelity-variants.json").read_text(encoding="utf-8"))
    texts.extend(_strings(variants))
    background = json.loads((FIXTURES / "adolescent-background.json").read_text(encoding="utf-8"))
    texts.extend(_strings(background))
    return texts


TRICKY_PASSAGES: list[list[tuple[str, str]]] = [
    [],
    [("p1", "")],
    [("p1", "   \n\t ")],
    [("p1", "Short.")],
    [("p1", "Hello there friend")],  # no terminator
    [("p1", "Hello there friend.")],
    [("p1", "Hello there friend...")],
    [("p1", "Hello there friend!?")],
    [("p1", "  Padded sentence here.  Another padded one!  ")],
    [("p1", "Dr. Lee saw him at 7.5 hours, i.e. late, at 1 a.m. and 2 p.m. e.g. daily.")],
    [("p1", "Mr. Smith, Mrs. Jones and Ms. Park met Dr. Who vs. Dr. No etc. today.")],
    [("p1", "Approx. ten minutes passed. Then more time passed.")],
    [("p1", "He walked.He talked.She wrote it down.")],  # dot before non-space
    [
        (
            "p1",
            "Same sentence repeated here. Same sentence repeated here. Same sentence repeated here.",
        )
    ],
    [("p1", "他喜欢数学。他不喜欢写字！你觉得呢？好")],  # CJK, min length 4
    [("p1", "好的。可以。明白了吗？")],
    [("p1", "全角ＡＢＣ　測試句子！Ｆｕｌｌ ｗｉｄｔｈ ｔｅｘｔ．")],
    [("p1", "Emoji \U0001f600 sentence ends here. Astral \U0001d11e chars count once.")],
    [("p1", "e\u0301 combining mark sentence stays verbatim. Next one follows here.")],
    [("p1", "Line one is here.\nLine two is here.\r\nLine three is here.")],
    [("p1", "a.b.c.d.e.f.g.h.i.j.k.l. m.n.o.p.q.r.s.t.u.v. and then a longer tail sentence.")],
    [("p1", "Mother says he sleeps late. Teacher said he reads slowly."), ("p2", "I feel tired.")],
    [("p1", "Dup text in two passages."), ("p2", "Dup text in two passages.")],
    [("p1", "x" * 100_000 + ". " + "y" * 10)],
    [("p1", ". . . . ."), ("p2", "..."), ("p3", "?!"), ("p4", "。。。")],
]

TRICKY_QUOTES: list[str] = [
    "",
    "   ",
    "The teacher notes he reads slowly.",
    "Mother reports he sleeps late",
    "母亲称他晚睡",
    "The client says I am tired",
    "I am tired",
    "i am tired",
    "Medical record shows allergies",
    "During testing he was observed to fidget",
    "Hospital stay after premature birth",
    "Standard score 85 at the 16th percentile",
    "His grandmother and cousin visit",
    "Grandparents",
    "FATHER SAYS HE WALKS",
    "他在学校成绩好",
    "他睡得晚，朋友很多",
    "Nothing relevant here at all",
    "Ａｌｌｅｒｇｙ in full width",
    "x" * 500 + " sleep",
    "sleep " + "z" * 500,
    "family history " + "q" * 100,
    "Teacher reports the school is fine",
    "He reads, writes and does math in class",
]

PROTECTED_TEXTS: list[str] = [
    "",
    "plain sentence",
    "The test items were shown to the child.",
    "test question 3",
    "Test Questions",
    "norm",
    "norms",
    "NORMS",
    "normal",
    "normally",
    "abnormal",
    "enormous",
    "the norm table was used",
    "normative tables",
    "norm tables",
    "scoring rules apply",
    "Scoring Key",
    "scoring criteria",
    "conversion table",
    "raw score table",
    "raw-score tables",
    "原题在这里",
    "使用了常模",
    "计分规则",
    "评分标准",
    "换算表",
    "常 模",
    "Ｎｏｒｍ　ｔａｂｌｅ",
    "ｎｏｒｍｓ",
    "ＴＥＳＴ　ＩＴＥＭＳ",
    "ｓｃｏｒｉｎｇ　ｒｕｌｅｓ",
    "ﬁne scoring rules",  # ligature fi before a protected phrase
    "n\u200borm table",  # zero-width space splits the term (see test note)
    "no\u00adrm",  # soft hyphen
    "TEST\u00a0ITEM",  # no-break space normalises to a space
    "test\u3000question",  # ideographic space
    "x" * 100_000 + " norms",
    "x" * 100_000,
]

IDENTIFIER_TEXTS: list[str] = [
    "",
    "no identifiers in this sentence",
    "Call 555-123-4567 or (555) 123-4567 or +1 555.123.4567 today",
    "Phone 5551234567 and 555 123 4567.",
    "SSN 123-45-6789 appears here",
    "Born 2015-03-04 and 03/04/2015 and 3-4-15 and March 4, 2015 and Sep 1st 2020",
    "Email jane.doe+tag@example.co.uk or a@b.io",
    "Visit https://example.com/a?b=c or www.example.org now",
    "Host 192.168.0.1 and 10.0.0.255",
    "ZIP 12345 and 12345-6789",
    "Fax: 555-123-4567 and fax number +1 555 123 4567",
    "MRN: AB12345 and medical record number 998877",
    "Member ID: 12345678, account # 99887766, license: ABC-123, device: SN12345",
    "VIN 1HGCM82633A004352 here",
    "Lives in Springfield, IL and also Salt Lake City, UT",
    "He is 93 years old and she is 101 yrs",
    "Maria Lopez saw Dr. Chen. maria lopez again, MARIA LOPEZ.",
    "Müller-Schmidt O'Brien (nickname) saw them",
    "电话 13800138000 和 2015-03-04 以及 邮箱 a@b.cn",
    "全角１２３－４５－６７８９ and ５５５－１２３－４５６７",
    "Dates 2015/3/4 3/4/2015 and 2015-13-45 (invalid month)",
    "[[NAME_0]] and [[TELEPHONE_1]] tokens already present",
    "x" * 20_000 + " 555-123-4567 " + "y" * 20_000,
    "Alpha Beta, CA " * 50,
]

NAME_SETS: list[tuple[str, ...]] = [
    (),
    ("Maria Lopez",),
    ("Maria", "Lopez", ""),
    ("  ",),
    ("O'Brien", "a.b", "(nickname)", "Müller-Schmidt"),
    ("Chen", "chen"),
    ("张三",),
]
