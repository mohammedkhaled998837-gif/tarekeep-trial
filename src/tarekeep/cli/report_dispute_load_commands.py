"""Disputes still open, and how long a customer has waited."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.dispute_load import open_disputes
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@reports.command("dispute-load")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=0,
    show_default=True,
    help="Only disputes open at least this many days.",
)
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def dispute_load_report(context: AppContext, over_days: int, out_path: str | None) -> None:
    """Every open dispute, the oldest first, with the money behind the statement."""
    if over_days < 0:
        raise InputError("over-days cannot be negative", code="input.negative_days")
    found = open_disputes(
        context.database.connection, today=context.clock.now().date(), over_days=over_days
    )
    rows = [
        (
            item.dispute_id,
            item.party_code,
            item.statement_id,
            item.raised_on.isoformat(),
            str(item.days_open),
            format_cents(item.closing_cents),
        )
        for item in found
    ]
    lines = list(table(("DISPUTE", "PARTY", "STATEMENT", "RAISED", "DAYS OPEN", "VALUE"), rows))
    lines.append("")
    lines.append(
        f"{len(found)} dispute(s) open over {format_cents(sum(i.closing_cents for i in found))} "
        f"of statements"
        if found
        else "no dispute is waiting for a decision"
    )
    payload: dict[str, object] = {
        "disputes": [item.payload() for item in found],
        "count": len(found),
        "closing_cents": sum(item.closing_cents for item in found),
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("dispute", "party", "statement", "raised", "days_open", "value"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
