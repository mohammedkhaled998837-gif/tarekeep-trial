"""Bulk movement of data in and out of a ledger: CSV imports, and the exports beside them.

Separate from backup and verify, which are about one file and its health; these are
about a new ledger being opened from an old one.
"""

from __future__ import annotations

import csv
import json
import sqlite3
import sys
from collections.abc import Callable
from pathlib import Path

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_input import read_csv
from tarekeep.cli.ledger_commands import ledger
from tarekeep.cli.output import Report, emit
from tarekeep.clock import parse_iso_date, to_timestamp
from tarekeep.domain import imports
from tarekeep.domain.export import (
    MOVEMENT_COLUMNS,
    ledger_document,
    movement_rows,
    party_document,
)
from tarekeep.domain.parties import require_party
from tarekeep.errors import InputError, PartialAnswer
from tarekeep.store.migrations import applied_versions


@ledger.command("import-movements")
@click.argument("path")
@click.option("--dry-run", "dry_run", is_flag=True, help="Validate the file without writing.")
@click.pass_obj
def import_movements(context: AppContext, path: str, dry_run: bool) -> None:
    """Import the movement history from a CSV, dated as it happened."""
    signer = context.signed_in()
    rows, headers = read_csv(path)
    imports.require_columns(headers, imports.MOVEMENT_COLUMNS, kind="movement")
    with context.database.transaction() as connection:
        outcome = _run_import(
            connection,
            lambda: imports.movements_from_rows(connection, context.clock, actor=signer, rows=rows),
            dry_run=dry_run,
        )
    _report_import(context, outcome)


@ledger.command("export")
@click.option("--out", "out_path", required=True, help="JSON file to write.")
@click.pass_obj
def export_ledger(context: AppContext, out_path: str) -> None:
    """Write the whole ledger as one JSON document, table by table."""
    connection = context.database.connection
    versions = applied_versions(connection)
    document = ledger_document(
        connection,
        exported_at=to_timestamp(context.clock.now()),
        schema_version=versions[-1] if versions else 0,
    )
    target = Path(out_path)
    target.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    total = sum(int(count) for count in document["counts"].values())
    emit(
        Report(
            payload={
                "written": str(target),
                "rows": total,
                "counts": document["counts"],
                "schema_version": document["schema_version"],
            },
            lines=(f"wrote {total} row(s) across {len(document['counts'])} tables to {target}",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@ledger.command("export-movements")
@click.option("--from", "from_text", required=True, help="First day of the period to export.")
@click.option("--to", "to_text", required=True, help="Last day of the period to export.")
@click.option("--party", "party_reference", default=None, help="Only one party's movements.")
@click.option("--out", "out_path", required=True, help="CSV file to write.")
@click.pass_obj
def export_movements(
    context: AppContext,
    from_text: str,
    to_text: str,
    party_reference: str | None,
    out_path: str,
) -> None:
    """Export the movement journal for a period as CSV for reconciliation."""
    connection = context.database.connection
    period_start = parse_iso_date(from_text, field="from")
    period_end = parse_iso_date(to_text, field="to")
    if period_end < period_start:
        raise InputError(
            "the period ends before it starts",
            code="report.period_out_of_order",
            since=period_start.isoformat(),
            until=period_end.isoformat(),
        )
    party_id = None if party_reference is None else require_party(connection, party_reference).id
    rows = movement_rows(
        connection,
        period_start=period_start,
        period_end=period_end,
        party_id=party_id,
    )
    target = Path(out_path)
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(MOVEMENT_COLUMNS))
        writer.writeheader()
        for row in rows:
            writer.writerow(row.as_record())
    emit(
        Report(
            payload={"written": str(target), "rows": len(rows)},
            lines=(f"wrote {len(rows)} movement(s) to {target}",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@ledger.command("export-party")
@click.argument("party_reference")
@click.option("--out", "out_path", default=None, help="Write the document here instead of stdout.")
@click.pass_obj
def export_party(context: AppContext, party_reference: str, out_path: str | None) -> None:
    """Export everything the ledger holds about one party as JSON."""
    document = party_document(context.database.connection, party_reference=party_reference)
    text = json.dumps(document, indent=2, sort_keys=True) + "\n"
    if out_path is not None:
        Path(out_path).write_text(text, encoding="utf-8")
        emit(
            Report(
                payload={"written": out_path, "party": document["party"]},
                lines=(f"wrote {out_path}",),
            ),
            as_json=context.as_json,
            out=sys.stdout,
        )
        return
    sys.stdout.write(text)


@ledger.command("import-parties")
@click.argument("path")
@click.option("--dry-run", "dry_run", is_flag=True, help="Validate the file without writing.")
@click.pass_obj
def import_parties(context: AppContext, path: str, dry_run: bool) -> None:
    """Import parties from a CSV with code, name and an optional role column."""
    signer = context.signed_in()
    rows, headers = read_csv(path)
    imports.require_columns(headers, imports.PARTY_COLUMNS, kind="party")
    with context.database.transaction() as connection:
        outcome = _run_import(
            connection,
            lambda: imports.parties(connection, context.clock, actor=signer, rows=rows),
            dry_run=dry_run,
        )
    _report_import(context, outcome)


@ledger.command("import-types")
@click.argument("path")
@click.option("--from", "from_text", default=None, help="Date the opening rate applies from.")
@click.option("--dry-run", "dry_run", is_flag=True, help="Validate the file without writing.")
@click.pass_obj
def import_types(context: AppContext, path: str, from_text: str | None, dry_run: bool) -> None:
    """Import container types from a CSV with code, name, tracking and deposit."""
    signer = context.signed_in()
    effective_from = (
        context.clock.now().date() if from_text is None else parse_iso_date(from_text, field="from")
    )
    rows, headers = read_csv(path)
    imports.require_columns(headers, imports.TYPE_COLUMNS, kind="container type")
    with context.database.transaction() as connection:
        outcome = _run_import(
            connection,
            lambda: imports.container_types(
                connection,
                context.clock,
                actor=signer,
                rows=rows,
                effective_from=effective_from,
            ),
            dry_run=dry_run,
        )
    _report_import(context, outcome)


def _run_import(
    connection: sqlite3.Connection,
    work: Callable[[], imports.ImportOutcome],
    *,
    dry_run: bool,
) -> imports.ImportOutcome:
    """Run an import inside a savepoint, keeping or discarding it as asked."""
    connection.execute("SAVEPOINT import_batch")
    outcome = work()
    if dry_run:
        connection.execute("ROLLBACK TO SAVEPOINT import_batch")
    connection.execute("RELEASE SAVEPOINT import_batch")
    return outcome


@ledger.command("import-containers")
@click.argument("path")
@click.option("--acquired", "acquired_text", default=None, help="Default acquisition date.")
@click.option("--dry-run", "dry_run", is_flag=True, help="Validate the file without writing.")
@click.pass_obj
def import_containers(
    context: AppContext, path: str, acquired_text: str | None, dry_run: bool
) -> None:
    """Import serial-tracked containers from a CSV with serial and type columns."""
    signer = context.signed_in()
    acquired_on = (
        context.clock.now().date()
        if acquired_text is None
        else parse_iso_date(acquired_text, field="acquired")
    )
    rows, headers = read_csv(path)
    imports.require_columns(headers, imports.CONTAINER_COLUMNS, kind="container")
    with context.database.transaction() as connection:
        outcome = _run_import(
            connection,
            lambda: imports.containers(
                connection,
                context.clock,
                actor=signer,
                rows=rows,
                acquired_on=acquired_on,
            ),
            dry_run=dry_run,
        )
    _report_import(context, outcome)


def _report_import(context: AppContext, outcome: imports.ImportOutcome) -> None:
    """Report what an import did, and refuse to call a partial run a success."""
    lines = [
        f"rows     {outcome.rows}",
        f"created  {outcome.created}",
        f"failed   {outcome.failed}",
    ]
    lines.extend(f"line {error.line}: {error.code}: {error.message}" for error in outcome.errors)
    emit(
        Report(payload={"import": outcome.payload()}, lines=tuple(lines)),
        as_json=context.as_json,
        out=sys.stdout,
    )
    if outcome.failed:
        raise PartialAnswer(
            f"{outcome.failed} of {outcome.rows} rows were refused",
            code="import.partial",
            failed=outcome.failed,
            rows=outcome.rows,
        )


registered = True
