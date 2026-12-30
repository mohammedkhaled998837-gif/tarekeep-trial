"""How long containers stay out, by type."""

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
from tarekeep.domain.turn_time import turn_times


@reports.command("turn-time")
@click.option(
    "--since", "since_text", default=None, help="First day; three months back by default."
)
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def turn_time(
    context: AppContext, since_text: str | None, until_text: str | None, out_path: str | None
) -> None:
    """How many days a container of each type is out before it comes back."""
    until = day_or_today(context, until_text, field="until")
    since = (
        until - timedelta(days=90)
        if since_text is None
        else parse_iso_date(since_text, field="since")
    )
    refuse_backwards(since, until)
    found = turn_times(context.database.connection, since=since, until=until)
    rows = [
        (
            item.type_code,
            item.type_name,
            str(item.returned),
            f"{item.average_days:.1f}",
            str(item.longest_days),
            str(item.still_out),
            str(item.oldest_days),
        )
        for item in found
    ]
    lines = list(
        table(("TYPE", "NAME", "RETURNED", "AVG DAYS", "LONGEST", "STILL OUT", "OLDEST"), rows)
    )
    lines.append("")
    lines.append(
        f"{len(found)} type(s) read over {since.isoformat()}..{until.isoformat()}"
        if found
        else f"nothing came back and nothing is out over {since.isoformat()}..{until.isoformat()}"
    )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "types": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("type", "name", "returned", "average_days", "longest", "still_out", "oldest"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
