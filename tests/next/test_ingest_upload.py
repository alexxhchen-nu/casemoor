"""Example tests for the IngestUpload use case (R4.1, R5.5; ADR 0012, 0013)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import pytest

from psychtool_next.application.ingest_upload import (
    MAX_UPLOAD_BYTES,
    UPLOAD_MESSAGES,
    IdentifierFinding,
    IdentifierOutcome,
    IngestUpload,
    ProcessedMaterial,
    UploadRejected,
    UploadRequest,
)

MARKER = "ZQXLEAKMARKER"


class Log:
    """One shared, ordered call log across every collaborator."""

    def __init__(self) -> None:
        self.events: list[str] = []


class FakeScreen:
    def __init__(self, log: Log, *, blocked_words: Sequence[str] = (), fail: bool = False) -> None:
        self.log = log
        self.blocked_words = blocked_words
        self.fail = fail

    def blocked_indexes(self, texts: Sequence[str]) -> Sequence[int]:
        self.log.events.append("screen")
        if self.fail:
            raise RuntimeError(f"screen exploded on {MARKER}")
        return [i for i, t in enumerate(texts) if any(w in t for w in self.blocked_words)]


class FakeIdentifiers:
    def __init__(self, log: Log, *, fail: bool = False, misaligned: bool = False) -> None:
        self.log = log
        self.fail = fail
        self.misaligned = misaligned
        self.seen: list[tuple[str, ...]] = []

    def process(self, texts: Sequence[str]) -> IdentifierOutcome:
        self.log.events.append("identifiers")
        self.seen.append(tuple(texts))
        if self.fail:
            raise RuntimeError(f"identifier failure {MARKER}")
        redacted = tuple(t.replace("Alice", "[NAME_1]") for t in texts)
        if self.misaligned:
            redacted = redacted[:-1]
        return IdentifierOutcome(
            redacted=redacted,
            token_map={"[NAME_1]": "Alice"},
            findings=(IdentifierFinding(category="name", label="Name"),),
        )


class FakeStore:
    def __init__(self, log: Log) -> None:
        self.log = log
        self.materials: list[tuple[str, ProcessedMaterial]] = []
        self.blocks: list[tuple[str, str, str, int]] = []

    def persist_material(self, case_id: str, material: ProcessedMaterial) -> int:
        self.log.events.append("store.persist")
        self.materials.append((case_id, material))
        return 1

    def record_protected_block(
        self, case_id: str, material_id: str, blocked_hash: str, blocked_count: int
    ) -> None:
        self.log.events.append("store.block")
        self.blocks.append((case_id, material_id, blocked_hash, blocked_count))


class Rig:
    def __init__(
        self,
        *,
        blocked_words: Sequence[str] = ("norm table",),
        screen_fails: bool = False,
        ids_fail: bool = False,
        misaligned: bool = False,
    ) -> None:
        self.log = Log()
        self.store = FakeStore(self.log)
        self.identifiers = FakeIdentifiers(self.log, fail=ids_fail, misaligned=misaligned)
        self.use_case = IngestUpload(
            store=self.store,
            screen=FakeScreen(self.log, blocked_words=blocked_words, fail=screen_fails),
            identifiers=self.identifiers,
        )

    def upload(
        self,
        data: bytes = b"First paragraph.\n\nAlice second paragraph.",
        *,
        filename: str = "notes.txt",
        confirmed: bool = True,
        material_id: str = "m1",
        kind: str = "case",
    ) -> object:
        return self.use_case.execute(
            UploadRequest(
                case_id="case1",
                material_id=material_id,
                filename=filename,
                data=data,
                title="Title",
                provider="Provider",
                date="2026-01-01",
                case_synthetic_confirmed=confirmed,
                kind=kind,
            )
        )


def reject(rig: Rig, **kwargs: object) -> UploadRejected:
    with pytest.raises(UploadRejected) as info:
        rig.upload(**kwargs)  # type: ignore[arg-type]
    return info.value


def test_accepted_upload_processes_identifiers_before_first_store_write() -> None:
    rig = Rig()
    result = rig.upload()
    assert rig.log.events == ["screen", "identifiers", "store.persist"]
    assert not any("transport" in e or "model" in e for e in rig.log.events)
    assert result.passage_count == 2  # type: ignore[attr-defined]
    assert result.requires_human_review is True  # type: ignore[attr-defined]


def test_store_receives_originals_redacted_text_and_token_map() -> None:
    rig = Rig()
    rig.upload()
    (case_id, material), = rig.store.materials
    assert case_id == "case1"
    assert material.passages == ("First paragraph.", "Alice second paragraph.")
    assert material.redacted_passages == ("First paragraph.", "[NAME_1] second paragraph.")
    assert material.token_map == {"[NAME_1]": "Alice"}
    assert rig.identifiers.seen == [("Title", "Provider", "2026-01-01", *material.passages)]


def test_bom_is_stripped_and_md_is_accepted() -> None:
    rig = Rig()
    rig.upload(b"\xef\xbb\xbfOnly paragraph.", filename="NOTES.MD")
    assert rig.store.materials[0][1].passages == ("Only paragraph.",)


def test_dims_kind_splits_per_non_empty_line() -> None:
    rig = Rig()
    rig.upload(b"one\ntwo\n\nthree", kind="dims")
    assert rig.store.materials[0][1].passages == ("one", "two", "three")


def test_exactly_ten_mib_is_accepted_and_one_more_byte_is_not() -> None:
    assert MAX_UPLOAD_BYTES == 10 * 1024 * 1024
    ok = Rig()
    ok.upload(b"a" * MAX_UPLOAD_BYTES)
    assert ok.log.events[-1] == "store.persist"
    big = Rig()
    assert reject(big, data=b"a" * (MAX_UPLOAD_BYTES + 1)).reason == "too_large"
    assert big.log.events == []


@pytest.mark.parametrize(
    ("filename", "data", "reason"),
    [
        ("scan.pdf", b"%PDF-1.4", "scan_not_supported"),
        ("scan.PNG", b"\x89PNG", "scan_not_supported"),
        ("a.jpg", b"x", "scan_not_supported"),
        ("a.jpeg", b"x", "scan_not_supported"),
        ("notes.docx", b"x", "unsupported_type"),
        ("noext", b"x", "unsupported_type"),
        ("bad.txt", b"\xff\xfe\x00bad", "not_utf8"),
        ("empty.txt", b"", "empty"),
        ("blank.md", b" \n\t\n", "empty"),
    ],
)
def test_rejections_use_fixed_reason_and_touch_nothing(
    filename: str, data: bytes, reason: str
) -> None:
    rig = Rig()
    error = reject(rig, filename=filename, data=data)
    assert error.reason == reason
    assert str(error) == UPLOAD_MESSAGES[reason]
    assert rig.log.events == []


def test_scan_rejection_message_explains_no_ocr() -> None:
    message = str(reject(Rig(), filename="x.pdf", data=b"x"))
    assert "not supported" in message
    assert ".txt or .md" in message


def test_unconfirmed_case_is_refused_before_anything_runs() -> None:
    rig = Rig()
    error = reject(rig, confirmed=False)
    assert error.reason == "confirmation_required"
    assert rig.log.events == []


@pytest.mark.parametrize("material_id", ["", "has space", "a/b", "x" * 65, f"{MARKER}!"])
def test_material_id_must_be_a_short_slug(material_id: str) -> None:
    rig = Rig()
    error = reject(rig, material_id=material_id)
    assert error.reason == "invalid_material"
    assert MARKER not in str(error)
    assert rig.log.events == []


def test_partial_block_drops_blocked_paragraphs_before_identifier_processing() -> None:
    rig = Rig()
    result = rig.upload(b"Keep this.\n\nThe norm table lists values.\n\nKeep that.")
    assert result.blocked_count == 1  # type: ignore[attr-defined]
    assert rig.log.events == ["screen", "identifiers", "store.persist"]
    material = rig.store.materials[0][1]
    assert material.passages == ("Keep this.", "Keep that.")
    assert material.blocked_count == 1
    assert material.blocked_hash is not None
    assert all("norm table" not in part for part in rig.identifiers.seen[0])


def test_all_blocked_rejects_audits_and_stores_no_material() -> None:
    rig = Rig()
    error = reject(rig, data=b"The norm table.\n\nAnother norm table.")
    assert error.reason == "protected_content"
    assert rig.log.events == ["screen", "store.block"]
    assert rig.store.materials == []
    (_, material_id, blocked_hash, count), = rig.store.blocks
    assert (material_id, count) == ("m1", 2)
    assert len(blocked_hash) == 64


def test_screen_failure_fails_closed_with_no_store_call() -> None:
    rig = Rig(screen_fails=True)
    error = reject(rig)
    assert error.reason == "protected_check_failed"
    assert MARKER not in str(error)
    assert rig.log.events == ["screen"]


@pytest.mark.parametrize("kwargs", [{"ids_fail": True}, {"misaligned": True}])
def test_identifier_failure_fails_closed_with_no_store_call(kwargs: Mapping[str, bool]) -> None:
    rig = Rig(**kwargs)
    error = reject(rig)
    assert error.reason == "identifier_check_failed"
    assert MARKER not in str(error)
    assert "store.persist" not in rig.log.events
    assert rig.store.materials == []


def test_rejections_never_echo_filename_or_content() -> None:
    cases: list[tuple[Rig, dict[str, object]]] = [
        (Rig(), {"filename": f"{MARKER}.docx", "data": MARKER.encode()}),
        (Rig(), {"filename": f"{MARKER}.pdf", "data": MARKER.encode()}),
        (Rig(), {"filename": f"{MARKER}.txt", "data": b"\xff" + MARKER.encode()}),
        (Rig(), {"filename": f"{MARKER}.txt", "data": MARKER.encode() * (MAX_UPLOAD_BYTES // 13)}),
        (Rig(), {"filename": f"{MARKER}.txt", "data": MARKER.encode(), "confirmed": False}),
        (
            Rig(blocked_words=(MARKER,)),
            {"filename": f"{MARKER}.txt", "data": f"norm {MARKER}".encode()},
        ),
        (Rig(screen_fails=True), {"filename": f"{MARKER}.txt", "data": MARKER.encode()}),
        (Rig(ids_fail=True), {"filename": f"{MARKER}.txt", "data": MARKER.encode()}),
    ]
    cases[3][1]["data"] = b"a" * (MAX_UPLOAD_BYTES + 1) + MARKER.encode()
    for rig, kwargs in cases:
        error = reject(rig, **kwargs)
        rendered = " ".join([str(error), repr(error), error.reason, *map(str, error.args)])
        assert MARKER not in rendered
        assert error.__cause__ is None or MARKER not in str(error.__cause__)


def test_unknown_reason_is_not_constructible() -> None:
    with pytest.raises(ValueError, match="unknown upload rejection reason"):
        UploadRejected("anything else")
