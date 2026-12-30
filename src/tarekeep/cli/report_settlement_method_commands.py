"""Deposit money read by the way it arrived."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.settlement_method import settlements_by_method
from tarekeep.money import format_cents


@reports.command("settlement-method")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def settlement_method_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Money taken and paid back in the period, by how it moved, the most first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = settlements_by_method(context.database.connection, since=since, until=until)
    rows = [
        (
            item.method,
            format_cents(item.collected_cents),
            str(item.collected_count),
            format_cents(item.refunded_cents),
            str(item.refunded_count),
            format_cents(item.net_cents),
        )
        for item in found
    ]
    lines = list(table(("METHOD", "TAKEN", "RECEIPTS", "REFUNDED", "REFUNDS", "NET"), rows))
    if not rows:
        lines.append(f"no deposit money moved between {since.isoformat()} and {until.isoformat()}")
    else:
        unrecorded = next((item for item in found if item.method == "not recorded"), None)
        lines.append("")
        lines.append(
            f"{len(found)} method(s), {format_cents(sum(item.total_cents for item in found))} moved"
        )
        if unrecorded is not None:
            lines.append(f"{format_cents(unrecorded.total_cents)} of it has no method written down")
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "total_cents": sum(item.total_cents for item in found),
        "methods": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=(
                "method",
                "collected_cents",
                "collected_count",
                "refunded_cents",
                "refunded_count",
                "net_cents",
            ),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
