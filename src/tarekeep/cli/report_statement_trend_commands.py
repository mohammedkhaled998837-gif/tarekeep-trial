"""What the statements issued each month came to."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.statement_trend import statement_trend
from tarekeep.money import format_cents


@reports.command("statement-trend")
@click.option("--since", "since_text", required=True, help="First period end to read.")
@click.option("--until", "until_text", default=None, help="Last period end; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def statement_trend_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """The statements still standing, by the month they cover, the newest first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = statement_trend(context.database.connection, since=since, until=until)
    rows = [
        (
            item.month,
            str(item.statements),
            str(item.parties),
            format_cents(item.closing_cents),
        )
        for item in found
    ]
    lines = list(table(("MONTH", "STATEMENTS", "CUSTOMERS", "CLOSING"), rows))
    if not rows:
        lines.append(
            f"no statement covers a period ending between {since.isoformat()} and "
            f"{until.isoformat()}"
        )
    else:
        lines.append("")
        lines.append(f"{len(found)} month(s) read, {found[0].month} the newest")
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "months": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("month", "statements", "customers", "closing"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
