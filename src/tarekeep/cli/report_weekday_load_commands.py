"""Which days of the week the yard actually works."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.weekday_load import weekday_load


@reports.command("weekday-load")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def weekday_load_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Issues and returns per weekday over the period, the busiest day first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = weekday_load(context.database.connection, since=since, until=until)
    rows = [
        (
            item.weekday,
            str(item.issues),
            str(item.issued),
            str(item.returns),
            str(item.returned),
            str(item.movements),
        )
        for item in found
    ]
    lines = list(table(("WEEKDAY", "ISSUES", "ISSUED", "RETURNS", "RETURNED", "MOVEMENTS"), rows))
    if not rows:
        lines.append(
            f"nothing was issued or returned between {since.isoformat()} and {until.isoformat()}"
        )
    else:
        lines.append("")
        lines.append(
            f"{sum(item.movements for item in found)} movement(s) over "
            f"{since.isoformat()}..{until.isoformat()}, busiest {found[0].weekday}"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "movements": sum(item.movements for item in found),
        "weekdays": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("weekday", "issues", "issued", "returns", "returned", "movements"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
