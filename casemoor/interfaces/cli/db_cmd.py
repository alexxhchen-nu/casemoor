"""``casemoor db migrate``: copy a database from before the rename to the new default file.

The command copies and verifies; it never moves, changes or deletes the source (rename R5.3,
R5.4). Messages are fixed. In ``--json`` mode a failure prints ``{"error": {"reason", "message"}}``
like the other commands, and the exit code is 1.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from casemoor.adapters.store import NotACaseStoreError, SchemaTooNewError, StoreError, location
from casemoor.adapters.store.db_migrate import MigrationError, migrate_store

db_app = typer.Typer(help="Database file commands.")


def _fail(reason: str, message: str, as_json: bool) -> NoReturn:
    if as_json:
        typer.echo(json.dumps({"error": {"reason": reason, "message": message}}))
    typer.echo(f"Error: {message}", err=True)
    raise typer.Exit(code=1)


@db_app.command("migrate")
def db_migrate(
    from_path: Annotated[
        Path | None,
        typer.Option("--from", help="Source file. Default: local-data/psychtool_next.db."),
    ] = None,
    to_path: Annotated[
        Path | None,
        typer.Option("--to", help="Target file, must not exist. Default: local-data/casemoor.db."),
    ] = None,
    as_json: Annotated[bool, typer.Option("--json", help="Print the result as JSON.")] = False,
) -> None:
    """Copy the old database to the new file, verify the copy and leave the old file in place."""
    source = location.previous_db_path() if from_path is None else from_path
    target = location.DEFAULT_DB_PATH if to_path is None else to_path
    try:
        result = migrate_store(source, target)
    except MigrationError as exc:
        _fail(exc.reason, str(exc), as_json)
    except NotACaseStoreError as exc:
        _fail("not_a_case_store", str(exc), as_json)
    except SchemaTooNewError as exc:
        _fail("schema_too_new", str(exc), as_json)
    except StoreError as exc:
        _fail("migration_failed", str(exc), as_json)
    if as_json:
        payload = {
            "migrated": True,
            "schema_version": result.schema_version,
            "tables": len(result.row_counts),
            "rows": result.total_rows,
            "row_counts": result.row_counts,
        }
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    typer.echo(
        f"migrated: copied and verified {len(result.row_counts)} tables, "
        f"{result.total_rows} rows (schema version {result.schema_version}); "
        "the original file was left in place"
    )
