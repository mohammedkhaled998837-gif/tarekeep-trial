"""Customers whose stock is all back and whose money is still held."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.refund_ready import refund_ready
from tarekeep.money import format_cents


@reports.command("refund-ready")
@click.option("--as-of", "as_of_text", default=None, help="The day to age against; today.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def refund_ready_report(context: AppContext, as_of_text: str | None, out_path: str | None) -> None:
    """Customers owed money with nothing of theirs out, the largest balance first."""
    on = day_or_today(context, as_of_text, field="as-of")
    found = refund_ready(context.database.connection, on=on)
    rows = [
        (
            item.party_code,
            item.party_name,
            format_cents(item.held_cents),
            "-" if item.last_moved_on is None else item.last_moved_on.isoformat(),
            "-" if item.days_waiting(on) is None else str(item.days_waiting(on)),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "HELD", "LAST MOVED", "DAYS"), rows))
    if not rows:
        lines.append(f"nobody is owed money with nothing out on {on.isoformat()}")
    else:
        lines.append("")
        lines.append(
            f"{len(found)} customer(s) owed {format_cents(sum(i.held_cents for i in found))}"
        )
    payload: dict[str, object] = {
        "as_of": on.isoformat(),
        "count": len(found),
        "held_cents": sum(item.held_cents for item in found),
        "parties": [item.payload(on) for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "held", "last_moved", "days"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
