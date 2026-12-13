"""Typer command surface (R7; ADR 0006) over the v2 case store.

Bare ``casemoor`` shows the startup banner, as the legacy CLI does. Subcommands
print no banner, so their output stays machine-readable. Colour is dropped when
stdout is not a terminal or ``NO_COLOR`` is set.

The profile defaults to ``fake``. Egress is three separate commands
(``egress prepare``, ``egress approve``, ``egress send``) and every one of them
goes through ``ProfilePolicy`` before a transport is chosen.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from casemoor.adapters.store import CaseStore, StoreError
from casemoor.adapters.store.location import announce_previous_store
from casemoor.application.sections import SectionService
from casemoor.config_env import warn_old_env
from casemoor.domain.section import SectionError
from casemoor.interfaces.cli import egress_flow, ingest, json_export
from casemoor.interfaces.cli.banner import render_banner
from casemoor.interfaces.cli.db_cmd import db_app
from casemoor.interfaces.cli.settings import Settings, load_settings
from casemoor.interfaces.tui.viewmodel import CLAIM_STATUSES, load_dashboard, set_claim_status

app = typer.Typer(
    help="Casemoor: source-traceable clinical writing (synthetic materials only).",
    no_args_is_help=False,
)
case_app = typer.Typer(help="Create and list cases.")
material_app = typer.Typer(help="Add and list materials of a case.")
claims_app = typer.Typer(help="Add, list and set the status of claims.")
fields_app = typer.Typer(help="Names to mask for a case.")
section_app = typer.Typer(help="Show and save sections.")
egress_app = typer.Typer(help="Prepare, approve and send one model request (three steps).")
app.add_typer(case_app, name="case")
app.add_typer(material_app, name="material")
app.add_typer(claims_app, name="claims")
app.add_typer(fields_app, name="fields")
app.add_typer(section_app, name="section")
app.add_typer(egress_app, name="egress")
app.add_typer(db_app, name="db")

CaseArg = Annotated[str, typer.Argument(help="Case id.")]


def _fail(message: str) -> NoReturn:
    typer.echo(f"Error: {message}", err=True)
    raise typer.Exit(code=1)


def _refuse(exc: ingest.IngestRefused, as_json: bool) -> NoReturn:
    """Exit 1 with a fixed message. In JSON mode the error is also a JSON object."""
    if as_json:
        typer.echo(json.dumps({"error": {"reason": exc.reason, "message": str(exc)}}))
    _fail(str(exc))


@contextmanager
def _open() -> Iterator[tuple[CaseStore, Settings]]:
    settings = load_settings()
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        store = CaseStore(settings.db_path)
    except StoreError as exc:
        _fail(str(exc))
    try:
        yield store, settings
    except StoreError as exc:
        _fail(str(exc))
    except SectionError as exc:
        _fail(exc.reason)
    except egress_flow.EgressRefused as exc:
        _fail(str(exc))
    finally:
        store.close()


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    no_dash: Annotated[
        bool, typer.Option("--no-dash", help="Show only the banner; do not hint at dash.")
    ] = False,
) -> None:
    warn_old_env()
    if ctx.invoked_subcommand != "db":  # the db command is the answer to this message
        announce_previous_store()
    if ctx.invoked_subcommand is not None:
        return
    use_color = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    sys.stdout.write(render_banner(load_settings().profile, use_color=use_color))
    if not no_dash:
        sys.stdout.write("\n打开仪表盘：casemoor dash <个案 id>\n")  # noqa: RUF001


# --- cases and materials ---------------------------------------------------------


@case_app.command("create")
def case_create(
    case_id: CaseArg,
    name: Annotated[str, typer.Option("--name", help="Display name (no real identifiers).")] = "",
    confirm_synthetic: Annotated[
        bool,
        typer.Option(
            "--confirm-synthetic",
            help="Confirm this case holds synthetic or public material only.",
        ),
    ] = False,
) -> None:
    """Create a case in the store. Uploads need the synthetic confirmation."""
    with _open() as (store, _):
        confirmed = datetime.now(UTC).isoformat() if confirm_synthetic else None
        store.create_case(case_id, name or case_id, synthetic_confirmed_at=confirmed)
    typer.echo(f"created case {case_id}")


@case_app.command("list")
def case_list() -> None:
    """List cases."""
    with _open() as (store, _):
        for case in store.list_cases():
            confirmed = "yes" if case.synthetic_confirmed_at else "no"
            typer.echo(f"{case.id}\t{case.name}\tsynthetic_confirmed={confirmed}")


@material_app.command("list")
def material_list(case_id: CaseArg) -> None:
    """List current material versions."""
    with _open() as (store, _):
        for m in store.list_materials(case_id):
            typer.echo(f"{m.id}\tv{m.version}\t{m.kind}\t{m.provider}\t{m.date}\t{m.title}")


@material_app.command("add")
def material_add(
    case_id: CaseArg,
    file: Annotated[Path, typer.Argument(help="UTF-8 .txt or .md file, at most 10 MiB.")],
    material_id: Annotated[str, typer.Option("--material-id", help="Short anonymous slug.")],
    title: Annotated[str, typer.Option("--title")],
    provider: Annotated[str, typer.Option("--provider")],
    date: Annotated[str, typer.Option("--date")],
    kind: Annotated[str, typer.Option("--kind", help="case or dims.")] = "case",
    as_json: Annotated[bool, typer.Option("--json", help="Print the result as JSON.")] = False,
) -> None:
    """Add a material. The case must be confirmed as synthetic (case create --confirm-synthetic)."""
    with _open() as (store, _):
        try:
            added = ingest.add_material(
                store,
                case_id,
                file,
                material_id=material_id,
                title=title,
                provider=provider,
                date=date,
                kind=kind,
            )
        except ingest.IngestRefused as exc:
            _refuse(exc, as_json)
    if as_json:
        typer.echo(json.dumps(added.as_json(), ensure_ascii=False, indent=2))
        return
    typer.echo(
        f"added material {added.material_id} v{added.version}: "
        f"{added.passage_count} passages, {added.evidence_count} evidence items"
    )
    if added.blocked_count:
        typer.echo(
            f"held back {added.blocked_count} paragraph(s): they appear to contain test "
            "items, norms or scoring rules; not stored, never sent"
        )
    if added.findings:
        typer.echo(
            f"identifier types found: {', '.join(sorted({f.label for f in added.findings}))}"
        )
    typer.echo("requires human review")


# --- claims and names --------------------------------------------------------------


@claims_app.command("list")
def claims_list(case_id: CaseArg) -> None:
    """List current claims."""
    with _open() as (store, _):
        for c in store.list_claims(case_id):
            typer.echo(f"{c.id}\t{c.status}\t{c.text}")


@claims_app.command("add")
def claims_add(
    case_id: CaseArg,
    material: Annotated[str, typer.Option("--material", help="Source material id.")],
    passage: Annotated[str, typer.Option("--passage", help="Source passage id, e.g. p001.")],
    evidence: Annotated[
        list[str], typer.Option("--evidence", help="Evidence id of this case; repeatable.")
    ],
    role: Annotated[
        str, typer.Option("--role", help="self_report, other_report or clinician_interpretation.")
    ],
    setting: Annotated[str, typer.Option("--setting", help="Observation setting.")],
    text: Annotated[
        str | None, typer.Option("--text", help="Claim text; defaults to the passage text.")
    ] = None,
    category: Annotated[str, typer.Option("--category")] = "source_statement",
    topic: Annotated[str, typer.Option("--topic")] = "general",
    event_time: Annotated[str | None, typer.Option("--event-time")] = None,
    as_json: Annotated[bool, typer.Option("--json", help="Print the result as JSON.")] = False,
) -> None:
    """Add a pending claim. Every evidence id must belong to this case and the material."""
    with _open() as (store, _):
        try:
            claim_id = ingest.add_claim(
                store,
                case_id,
                material_id=material,
                passage_id=passage,
                provider_role=role,
                observation_setting=setting,
                evidence_ids=evidence,
                text=text,
                category=category,
                topic=topic,
                event_time=event_time,
            )
        except ingest.IngestRefused as exc:
            _refuse(exc, as_json)
        claim = store.get_claim(case_id, claim_id)
    if as_json:
        typer.echo(
            json.dumps(
                {
                    "id": claim_id,
                    "status": claim.status if claim else "pending",
                    "evidence_ids": list(claim.evidence_ids) if claim else list(evidence),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return
    typer.echo(f"added claim {claim_id} (pending)")


@claims_app.command("status")
def claims_status(
    case_id: CaseArg,
    claim_id: Annotated[str, typer.Argument(help="Claim id.")],
    status: Annotated[str, typer.Argument(help=f"One of: {', '.join(CLAIM_STATUSES)}.")],
) -> None:
    """Set a claim's verification status."""
    if status not in CLAIM_STATUSES:
        _fail(f"status must be one of: {', '.join(CLAIM_STATUSES)}")
    with _open() as (store, _):
        set_claim_status(store, case_id, claim_id, status)
    typer.echo(f"claim {claim_id} -> {status}")


@fields_app.command("set")
def fields_set(
    case_id: CaseArg,
    name: Annotated[list[str], typer.Option("--name", help="Identifying name; repeatable.")],
) -> None:
    """Replace the identifying names masked for this case."""
    with _open() as (store, _):
        store.set_known_names(case_id, name)
    typer.echo(f"saved {len(set(name))} known names for redaction")


@fields_app.command("list")
def fields_list(case_id: CaseArg) -> None:
    """List the identifying names masked for this case."""
    with _open() as (store, _):
        for n in store.list_known_names(case_id):
            typer.echo(n)


# --- sections ------------------------------------------------------------------------


@section_app.command("list")
def section_list(case_id: CaseArg) -> None:
    """List sections and their state."""
    with _open() as (store, _):
        model = load_dashboard(store, case_id)
        if model is None:
            _fail("case does not exist")
        for s in model.sections:
            typer.echo(f"{s.key}\t{s.state}")


@section_app.command("show")
def section_show(
    case_id: CaseArg, key: Annotated[str, typer.Argument(help="Section key.")]
) -> None:
    """Print a section's text."""
    with _open() as (store, _):
        section = store.get_section(case_id, key)
        if section is None:
            _fail("section does not exist")
        typer.echo(section.text)


@section_app.command("save")
def section_save(
    case_id: CaseArg,
    key: Annotated[str, typer.Argument(help="Section key.")],
    file: Annotated[Path, typer.Option("--file", help="UTF-8 text file with the section text.")],
    actor: Annotated[str, typer.Option("--actor", help="Audit actor id.")] = "cli",
) -> None:
    """Save the section text (explicit save; changed text clears approval)."""
    try:
        text = file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        _fail("the text file could not be read as UTF-8")
    with _open() as (store, _):
        state = SectionService(store).save_section(case_id, key, text, actor=actor)
    typer.echo(f"saved section {key} (approved: {'yes' if state.approved else 'no'})")


# --- egress: prepare, approve, send ----------------------------------------------------


@egress_app.command("prepare")
def egress_prepare(
    case_id: CaseArg,
    request_id: Annotated[str, typer.Argument(help="New request id.")],
    claim_id: Annotated[
        list[str], typer.Option("--claim-id", help="Claim to include; repeatable.")
    ],
    instructions: Annotated[str, typer.Option("--instructions", help="Drafting instructions.")],
) -> None:
    """Step 1: stage a request and show the exact content, destination and hash."""
    with _open() as (store, settings):
        staged = egress_flow.prepare_request(
            store, settings, case_id, request_id, claim_id, instructions
        )
    typer.echo(f"request_id: {request_id}")
    typer.echo("state: prepared")
    typer.echo(f"destination: {staged.destination}")
    typer.echo(f"sources: {', '.join(f'{m} v{v}' for m, v in staged.source_versions)}")
    typer.echo(f"hash: {staged.content_hash}")
    typer.echo("content:")
    typer.echo(staged.content)


@egress_app.command("show")
def egress_show(case_id: CaseArg, request_id: Annotated[str, typer.Argument()]) -> None:
    """Show a staged request exactly as stored."""
    with _open() as (store, _):
        record = egress_flow.show_request(store, case_id, request_id)
    typer.echo(f"request_id: {record.id}")
    typer.echo(f"state: {record.state.value}")
    typer.echo(f"destination: {record.destination}")
    typer.echo(f"hash: {record.content_hash}")
    typer.echo("content:")
    typer.echo(record.content)


@egress_app.command("approve")
def egress_approve(
    case_id: CaseArg,
    request_id: Annotated[str, typer.Argument()],
    hash_: Annotated[str, typer.Option("--hash", help="The hash you reviewed in the preview.")],
    reviewer: Annotated[str, typer.Option("--reviewer", help="Reviewer id.")],
) -> None:
    """Step 2: approve the exact content whose hash you reviewed. Does not send."""
    with _open() as (store, _):
        egress_flow.approve_request(store, case_id, request_id, hash_, reviewer)
    typer.echo("state: approved (not sent)")


@egress_app.command("send")
def egress_send(
    case_id: CaseArg,
    request_id: Annotated[str, typer.Argument()],
    section: Annotated[
        str, typer.Option("--section", help="Section key that receives the unsaved draft.")
    ],
) -> None:
    """Step 3: send the approved request once. The reply becomes an unsaved draft."""
    with _open() as (store, settings):
        result = egress_flow.send_request(store, settings, case_id, request_id, section)
    typer.echo(f"state: {result.state.value}")
    if result.blocked_categories:
        typer.echo(f"output withheld: {', '.join(result.blocked_categories)}")
    if result.text is not None and not result.stored:
        typer.echo("The reply could not be stored. It is shown here and is not saved:", err=True)
        typer.echo(result.text)
        raise typer.Exit(code=1)
    if result.stored:
        typer.echo(f"stored as unsaved draft in section {section}")
    elif result.state.value == "uncertain":
        typer.echo("delivery is uncertain; this request cannot be sent again", err=True)
        raise typer.Exit(code=1)
    elif result.state.value == "blocked":
        raise typer.Exit(code=1)


# --- review, export, dash -----------------------------------------------------------------


@app.command()
def review(case_id: CaseArg) -> None:
    """Summarise claim, section and egress counts for a case (JSON)."""
    with _open() as (store, _):
        model = load_dashboard(store, case_id)
    if model is None:
        _fail("case does not exist")
    typer.echo(json.dumps(model.summary, ensure_ascii=False, indent=2))


@app.command()
def export(
    workspace: Annotated[Path, typer.Argument(help="A JSON workspace directory (ADR 0005).")],
    draft_id: Annotated[str, typer.Option("--draft-id")],
    out: Annotated[Path, typer.Option("--out", help="Target file to write.")],
) -> None:
    """Export a draft and its source index from a JSON workspace.

    Works on JSON workspaces only. It does not read the SQLite store, and the
    web workbench has no export.
    """
    try:
        draft = json_export.load_draft(workspace, draft_id)
        typer.echo("preview:")
        typer.echo(draft.text)
        typer.echo(f"sources: {len(draft.sources)}")
        json_export.export_draft(workspace, draft_id, out)
    except json_export.ExportError as exc:
        _fail(str(exc))
    except OSError:
        _fail("the export target could not be written")
    typer.echo(f"exported to {out}")


@app.command("dash")
def dash_cmd(case_id: CaseArg) -> None:
    """Open the interactive dashboard for a case."""
    from casemoor.interfaces.tui.app import DashApp

    settings = load_settings()
    with _open() as (store, _):
        if store.get_case(case_id) is None:
            _fail("case does not exist")
    DashApp(settings.db_path, case_id).run()


if __name__ == "__main__":
    app()
