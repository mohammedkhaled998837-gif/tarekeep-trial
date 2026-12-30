"""The money still owed on statements already issued."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.open_statements import open_statements
from tarekeep.money import format_cents


@reports.command("open-statements")
@click.option("--since", "since_text", required=True, help="First day a statement was issued.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def open_statement_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Statements issued in the period with no collection behind them, the oldest first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = open_statements(context.database.connection, since=since, until=until)
    rows = [
        (
            item.statement_id,
            item.party_code,
            item.party_name,
            item.issued_on.isoformat(),
            format_cents(item.closing_cents),
            str(item.days_open),
            item.bucket(),
        )
        for item in found
    ]
    lines = list(table(("STATEMENT", "PARTY", "NAME", "ISSUED", "CLOSING", "DAYS", "AGE"), rows))
    if not rows:
        lines.append(
            f"every statement issued between {since.isoformat()} and {until.isoformat()} "
            "has been paid"
        )
    else:
        total = sum(item.closing_cents for item in found)
        oldest = max(item.days_open for item in found)
        lines.append("")
        lines.append(
            f"{len(found)} statement(s) open, {format_cents(total)} owed, "
            f"{oldest} day(s) the oldest"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "count": len(found),
        "owed_cents": sum(item.closing_cents for item in found),
        "oldest_days": max((item.days_open for item in found), default=0),
        "statements": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("statement", "party", "name", "issued_on", "closing_cents", "days_open"),
            rows=[row[:6] for row in rows],
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
