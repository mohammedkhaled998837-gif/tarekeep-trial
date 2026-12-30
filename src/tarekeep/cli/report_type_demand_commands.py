"""What each type was asked for, month by month."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.type_demand import type_demand


@reports.command("type-demand")
@click.option("--since", "since_text", required=True, help="First day of the stretch.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--type", "type_code", default=None, help="Only one container type, by code.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def type_demand_report(
    context: AppContext,
    since_text: str,
    until_text: str | None,
    type_code: str | None,
    out_path: str | None,
) -> None:
    """Issues per type per month, the newest month first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = type_demand(context.database.connection, since=since, until=until)
    if type_code is not None:
        found = tuple(item for item in found if item.type_code == type_code)
    rows = [(item.month, item.type_code, str(item.issues), str(item.quantity)) for item in found]
    lines = list(table(("MONTH", "TYPE", "ISSUES", "CONTAINERS"), rows))
    if not rows:
        lines.append(f"nothing was issued between {since.isoformat()} and {until.isoformat()}")
    else:
        months = {item.month for item in found}
        lines.append("")
        lines.append(
            f"{sum(item.quantity for item in found)} container(s) over {len(months)} month(s)"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "points": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("month", "type", "issues", "quantity"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
