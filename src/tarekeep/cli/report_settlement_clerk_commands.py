"""Which clerk took which money."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.settlement_clerk import settlement_clerks
from tarekeep.money import format_cents


@reports.command("settlement-clerk")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def settlement_clerk_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Receipts in the period grouped by the actor who recorded them, the most receipts first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = settlement_clerks(context.database.connection, since=since, until=until)
    rows = [
        (
            item.actor_name,
            str(item.receipts),
            format_cents(item.collected_cents),
            format_cents(item.refunded_cents),
            format_cents(item.net_cents),
        )
        for item in found
    ]
    lines = list(table(("ACTOR", "RECEIPTS", "TAKEN", "REFUNDED", "NET"), rows))
    if not rows:
        lines.append(f"no money moved between {since.isoformat()} and {until.isoformat()}")
    else:
        lines.append("")
        lines.append(
            f"{len(found)} actor(s), {format_cents(sum(item.net_cents for item in found))} net"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "receipts": sum(item.receipts for item in found),
        "net_cents": sum(item.net_cents for item in found),
        "actors": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("actor", "receipts", "collected_cents", "refunded_cents", "net_cents"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
