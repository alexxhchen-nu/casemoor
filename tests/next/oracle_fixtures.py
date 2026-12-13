"""Oracle_Fixtures: exact, deterministic JSON for recorded legacy outputs.

Task 3.1 (casemoor-rename, Requirements 3.1, 3.2). A fixture file holds one
function: ``{"function": str, "cases": [{"input": ..., "output": ...}]}``. The
differential tests encode the rebuilt function's result with ``encode`` and
compare it to the recorded ``output`` exactly. This module imports nothing from
the legacy package. The files were written once by a recorder (``tests/oracle_record.py``)
that called the legacy package; both were removed in casemoor-rename task 3.3. The last
commit that still has the recorder and the package is ``5e3f197``.

Encoding (every tag starts with ``$``; a plain dict never has such a key):

- ``None``, ``bool``, ``int``, ``str`` pass through. A float is rejected, so a
  recorded number can never be ambiguous.
- ``str`` longer than ``RLE_MIN`` made of long runs becomes ``{"$rle": [[ch, n]]}``.
- ``tuple`` -> ``{"$tuple": [...]}``; ``list`` stays a list, so the two never mix.
- ``set``/``frozenset`` -> ``{"$set": [...]}`` sorted by their JSON text.
- ``dict`` with only ``str`` keys that do not start with ``$`` stays a dict;
  any other dict -> ``{"$dict": [[key, value], ...]}`` sorted by key JSON text.
- ``Enum`` -> ``{"$enum": class name, "name": member name}``.
- dataclass instance -> ``{"$dataclass": class name, "fields": {...}}``.
- compiled regex -> ``{"$pattern": [pattern, flags]}``.
- exception instance -> ``{"$error": class name, "message": str}``.
"""

from __future__ import annotations

import dataclasses
import itertools
import json
import re
from collections.abc import Callable
from enum import Enum
from pathlib import Path
from typing import Any, NamedTuple

ORACLE_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "oracle"
RLE_MIN = 1000


class Case(NamedTuple):
    input: Any
    output: Any


def _dumps(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"))


def _encode_str(value: str) -> object:
    if len(value) > RLE_MIN:
        runs = [[ch, len(list(group))] for ch, group in itertools.groupby(value)]
        if len(runs) * 8 < len(value):
            return {"$rle": runs}
    return value


def encode(value: object) -> Any:
    """The exact JSON-able form of ``value`` (see the module docstring)."""
    if value is None or isinstance(value, (bool, int)) and not isinstance(value, Enum):
        return value
    if isinstance(value, float):
        raise TypeError("floats are not allowed in Oracle_Fixtures")
    if isinstance(value, str) and not isinstance(value, Enum):
        return _encode_str(value)
    if isinstance(value, Enum):
        return {"$enum": type(value).__name__, "name": value.name}
    if isinstance(value, tuple):
        return {"$tuple": [encode(v) for v in value]}
    if isinstance(value, list):
        return [encode(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return {"$set": sorted((encode(v) for v in value), key=_dumps)}
    if isinstance(value, dict):
        if all(isinstance(k, str) and not k.startswith("$") for k in value):
            return {k: encode(v) for k, v in value.items()}
        pairs = [[encode(k), encode(v)] for k, v in value.items()]
        return {"$dict": sorted(pairs, key=lambda p: _dumps(p[0]))}
    if isinstance(value, re.Pattern):
        return {"$pattern": [value.pattern, value.flags]}
    if isinstance(value, BaseException):
        return {"$error": type(value).__name__, "message": str(value)}
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        fields = {f.name: encode(getattr(value, f.name)) for f in dataclasses.fields(value)}
        return {"$dataclass": type(value).__name__, "fields": fields}
    raise TypeError(f"cannot encode {type(value).__name__} in an Oracle_Fixture")


def decode(value: Any) -> Any:
    """Invert ``encode`` for inputs: tuples, run-length strings, dicts and sets."""
    if isinstance(value, list):
        return [decode(v) for v in value]
    if not isinstance(value, dict):
        return value
    if set(value) == {"$tuple"}:
        return tuple(decode(v) for v in value["$tuple"])
    if set(value) == {"$rle"}:
        return "".join(ch * n for ch, n in value["$rle"])
    if set(value) == {"$set"}:
        return frozenset(decode(v) for v in value["$set"])
    if set(value) == {"$dict"}:
        return {decode(k): decode(v) for k, v in value["$dict"]}
    return {k: decode(v) for k, v in value.items()}


def outcome(call: Callable[[], object], *, message: bool = True) -> Any:
    """Encoded result of ``call``, or an ``$error`` record for the errors fixtures expect."""
    try:
        return encode(call())
    except (KeyError, ValueError, IndexError) as error:
        # Name the builtin family, so a ValueError subclass (pydantic's ValidationError
        # in the legacy code) and a plain ValueError in the rebuild compare equal.
        family = next(c for c in (KeyError, IndexError, ValueError) if isinstance(error, c))
        record: dict[str, object] = {"$error": family.__name__}
        if message:
            record["message"] = str(error)
        return record


def dump_fixture(path: Path, function: str, cases: list[Case]) -> None:
    """Write one fixture file: sorted keys, ASCII only, one case per line, LF endings.

    ``Case.input`` is a plain Python value and is encoded here. ``Case.output`` must
    already be encoded (``encode`` or ``outcome``), so it is written as given.
    """
    lines = [_dumps({"input": encode(c.input), "output": c.output}) for c in cases]
    text = '{"cases":[\n' + ",\n".join(lines) + '\n],"function":' + _dumps(function) + "}\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("ascii"))


def load(name: str) -> list[Case]:
    """Cases of ``tests/fixtures/oracle/<name>.json`` with inputs decoded."""
    data = json.loads((ORACLE_DIR / f"{name}.json").read_text(encoding="ascii"))
    assert set(data) == {"function", "cases"}, name
    assert isinstance(data["function"], str) and data["function"], name
    return [Case(decode(c["input"]), c["output"]) for c in data["cases"]]
