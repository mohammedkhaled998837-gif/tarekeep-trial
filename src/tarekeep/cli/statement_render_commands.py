"""Putting a statement in front of somebody: a page, a batch, a CSV."""

from __future__ import annotations

import csv
import sqlite3
import sys
from datetime import date
from pathlib import Path

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.output import Report, emit
from tarekeep.cli.statement_commands import statement_group
from tarekeep.clock import parse_iso_date
from tarekeep.domain import statements
from tarekeep.domain.container_types import list_types
from tarekeep.domain.export import STATEMENT_COLUMNS, statement_rows
from tarekeep.domain.parties import list_parties, require_party
from tarekeep.domain.statement_render import render_batch, render_statement
from tarekeep.errors import InputError


def _period(from_text: str, to_text: str) -> tuple[date, date]:
    """The two ends of the period a batch covers, refused when they are reversed."""
    period_start = parse_iso_date(from_text, field="from")
    period_end = parse_iso_date(to_text, field="to")
    if period_end < period_start:
        raise InputError(
            "the period ends before it starts",
            code="input.bad_period",
            period_start=period_start.isoformat(),
            period_end=period_end.isoformat(),
        )
    return period_start, period_end


def _type_codes(connection: sqlite3.Connection) -> dict[str, str]:
    """Type id to code, which is how a page names a crate to a customer."""
    return {kind.id: kind.code for kind in list_types(connection, include_inactive=True)}


def _write(target_path: str, body: str) -> Path:
    """Write a rendered document and hand back where it landed."""
    target = Path(target_path)
    target.write_text(body, encoding="utf-8")
    return target


@statement_group.command("render")
@click.argument("statement_id")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def render_command(context: AppContext, statement_id: str, out_path: str) -> None:
    """Write one statement as a self-contained HTML page for a customer."""
    connection = context.database.connection
    statement = statements.find(connection, statement_id)
    party = require_party(connection, statement.party_id)
    body = render_statement(statement=statement, party=party, type_codes=_type_codes(connection))
    target = _write(out_path, body)
    emit(
        Report(
            payload={"written": str(target), "bytes": len(body), "statement": statement.id},
            lines=(f"wrote {target}",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@statement_group.command("render-all")
@click.option("--from", "from_text", required=True, help="First day of the period to render.")
@click.option("--to", "to_text", required=True, help="Last day of the period to render.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def render_all_command(context: AppContext, from_text: str, to_text: str, out_path: str) -> None:
    """Render every issued statement in a period as one document."""
    connection = context.database.connection
    period_start, period_end = _period(from_text, to_text)
    found = statements.issued_between(connection, period_start=period_start, period_end=period_end)
    pages = [(statement, require_party(connection, statement.party_id)) for statement in found]
    body = render_batch(pages=pages, type_codes=_type_codes(connection))
    target = _write(out_path, body)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "statements": [statement.id for statement, _ in pages],
            },
            lines=(f"wrote {len(pages)} statement(s) to {target}",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@statement_group.command("export")
@click.option("--from", "from_text", required=True, help="First day of the period to export.")
@click.option("--to", "to_text", required=True, help="Last day of the period to export.")
@click.option("--out", "out_path", required=True, help="CSV file to write.")
@click.option("--tag", "tag", default=None, help="Only the customers carrying this label.")
@click.pass_obj
def export_lines(
    context: AppContext, from_text: str, to_text: str, out_path: str, tag: str | None
) -> None:
    """Export every issued statement line in a period as CSV for accounting."""
    period_start, period_end = _period(from_text, to_text)
    rows = statement_rows(
        context.database.connection, period_start=period_start, period_end=period_end
    )
    if tag is not None and tag.strip():
        connection = context.database.connection
        tagged = list_parties(connection, tag=tag, include_inactive=True)
        wanted = {party.code for party in tagged}
        rows = [row for row in rows if row.party_code in wanted]
    target = Path(out_path)
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(STATEMENT_COLUMNS))
        writer.writeheader()
        for row in rows:
            writer.writerow(row.as_record())
    emit(
        Report(
            payload={"written": str(target), "rows": len(rows)},
            lines=(f"wrote {len(rows)} line(s) to {target}",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )
