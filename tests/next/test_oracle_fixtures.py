"""Unit tests for the Oracle_Fixture codec (casemoor-rename task 3.1, R3.1, R3.2)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import pytest
from tests.next import oracle_fixtures as oracle


class Colour(Enum):
    RED = "red"


@dataclass(frozen=True)
class Point:
    x: int
    y: tuple[int, ...]


def test_tuples_lists_sets_and_dicts_stay_distinct() -> None:
    assert oracle.encode((1, 2)) == {"$tuple": [1, 2]}
    assert oracle.encode([1, 2]) == [1, 2]
    assert oracle.encode(frozenset({"b", "a"})) == {"$set": ["a", "b"]}
    assert oracle.encode({"a": (1,)}) == {"a": {"$tuple": [1]}}
    assert oracle.encode({1: "x"}) == {"$dict": [[1, "x"]]}
    assert oracle.encode({"$tuple": 1}) == {"$dict": [["$tuple", 1]]}


def test_enums_dataclasses_patterns_and_errors_are_explicit() -> None:
    assert oracle.encode(Colour.RED) == {"$enum": "Colour", "name": "RED"}
    assert oracle.encode(Point(1, (2,))) == {
        "$dataclass": "Point",
        "fields": {"x": 1, "y": {"$tuple": [2]}},
    }
    assert oracle.encode(re.compile("a+", re.I)) == {"$pattern": ["a+", int(re.I) | 32]}
    assert oracle.encode(ValueError("bad")) == {"$error": "ValueError", "message": "bad"}


def test_floats_and_unknown_types_are_rejected() -> None:
    with pytest.raises(TypeError, match="floats"):
        oracle.encode(0.5)
    with pytest.raises(TypeError, match="cannot encode"):
        oracle.encode(object())


def test_long_runs_round_trip_through_run_length_encoding() -> None:
    text = "x" * 5000 + ". " + "y" * 10
    encoded = oracle.encode(text)
    assert encoded == {"$rle": [["x", 5000], [".", 1], [" ", 1], ["y", 10]]}
    assert oracle.decode(encoded) == text
    ordinary = "word " * 400
    assert oracle.encode(ordinary) == ordinary


def test_decode_inverts_encode_for_inputs() -> None:
    value = {"rows": [("a", 1, [("b", 2)])], "names": ("x", "y"), "n": None, "ok": True}
    assert oracle.decode(json.loads(json.dumps(oracle.encode(value)))) == value


def test_outcome_names_the_builtin_error_family() -> None:
    def boom() -> None:
        raise KeyError("k")

    assert oracle.outcome(boom) == {"$error": "KeyError", "message": "'k'"}
    assert oracle.outcome(lambda: int("x"), message=False) == {"$error": "ValueError"}
    assert oracle.outcome(lambda: (1, "a")) == {"$tuple": [1, "a"]}


def test_dump_is_deterministic_ascii_and_loads_back(tmp_path: Path) -> None:
    cases = [
        oracle.Case({"b": (1, "é"), "a": "好"}, oracle.encode(["😀", None])),
        oracle.Case(None, oracle.encode(True)),
    ]
    first, second = tmp_path / "a.json", tmp_path / "b.json"
    oracle.dump_fixture(first, "area.function", cases)
    oracle.dump_fixture(second, "area.function", list(cases))
    assert first.read_bytes() == second.read_bytes()
    raw = first.read_bytes()
    assert raw.isascii()
    assert b"\r" not in raw
    data = json.loads(raw)
    assert data["function"] == "area.function"
    assert list(data["cases"][0]["input"]) == ["a", "b"]  # sorted keys


def test_every_recorded_fixture_has_the_documented_shape() -> None:
    files = sorted(oracle.ORACLE_DIR.glob("*.json"))
    assert len(files) >= 40
    for path in files:
        data = json.loads(path.read_text(encoding="ascii"))
        assert set(data) == {"function", "cases"}, path.name
        assert data["cases"], path.name
        for case in data["cases"]:
            assert set(case) == {"input", "output"}, path.name
