"""Statements issued with nothing on them."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.empty_statements import empty_statements


@reports.command("empty-statements")
@click.option("--since", "since_text", required=True, help="First day a statement was issued.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def empty_statement_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Statements issued in the period with no line on them, the newest period first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = empty_statements(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            f"{item.period_start.isoformat()}..{item.period_end.isoformat()}",
            item.status,
            "yes" if item.delivered else "no",
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "PERIOD", "STATUS", "DELIVERED"), rows))
    if not rows:
        lines.append(
            f"every statement issued between {since.isoformat()} and {until.isoformat()} "
            "carried a line"
        )
    else:
        delivered = sum(1 for item in found if item.delivered)
        lines.append("")
        lines.append(f"{len(found)} empty statement(s), {delivered} already handed over")
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "count": len(found),
        "delivered": sum(1 for item in found if item.delivered),
        "statements": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "period", "status", "delivered"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
