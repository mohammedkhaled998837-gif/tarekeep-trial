"""Days in a stretch with nothing written down."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.movement_gaps import movement_gaps


@reports.command("movement-gaps")
@click.option("--since", "since_text", required=True, help="First day of the stretch.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def movement_gap_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """The days in the stretch with no movement on them, the earliest first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    reading = movement_gaps(context.database.connection, since=since, until=until)
    rows = [(gap.on.isoformat(), gap.weekday) for gap in reading.gaps]
    lines = list(table(("DAY", "WEEKDAY"), rows))
    if not rows:
        lines.append(
            f"something moved on every day between {since.isoformat()} and {until.isoformat()}"
        )
    else:
        lines.append("")
        lines.append(
            f"{len(reading.gaps)} quiet day(s) of {reading.days} over "
            f"{since.isoformat()}..{until.isoformat()}"
        )
    payload = reading.payload()
    if out_path is not None:
        target = write_csv(out_path, headers=("day", "weekday"), rows=rows)
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
