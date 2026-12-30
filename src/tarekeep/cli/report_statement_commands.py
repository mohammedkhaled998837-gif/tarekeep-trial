"""What went out and when: the statement handovers, read across the whole depot."""

from __future__ import annotations

import sys
from datetime import timedelta

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.statement_delivery import between


@reports.command("handovers")
@click.option(
    "--since", "since_text", default=None, help="First day to read; a week back by default."
)
@click.option("--until", "until_text", default=None, help="Last day to read; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def handovers(
    context: AppContext, since_text: str | None, until_text: str | None, out_path: str | None
) -> None:
    """Every statement handed to a customer over a stretch of days."""
    connection = context.database.connection
    until = day_or_today(context, until_text, field="until")
    since = (
        until - timedelta(days=7)
        if since_text is None
        else parse_iso_date(since_text, field="since")
    )
    refuse_backwards(since, until)
    found = between(connection, since=since, until=until)
    rows = [
        (
            item.delivered_on.isoformat(),
            item.party_code,
            f"{item.period_start.isoformat()}..{item.period_end.isoformat()}",
            item.method,
            item.recipient or "-",
            item.recorded_by,
        )
        for item in found
    ]
    lines = list(table(("WHEN", "PARTY", "PERIOD", "HOW", "TO WHOM", "RECORDED BY"), rows))
    lines.append("")
    lines.append(
        f"{len(found)} statement(s) handed over between {since.isoformat()} and {until.isoformat()}"
        if found
        else f"nothing was handed over between {since.isoformat()} and {until.isoformat()}"
    )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "deliveries": [item.payload() for item in found],
        "count": len(found),
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("when", "party", "period", "how", "to_whom", "recorded_by"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
