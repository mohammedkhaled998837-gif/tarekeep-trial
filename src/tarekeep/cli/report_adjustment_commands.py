"""Stock the ledger moved without a container changing hands."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.adjustments import adjustments


@reports.command("adjustments")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def adjustment_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Every adjustment in the period, the biggest move first, with who signed it."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    reading = adjustments(context.database.connection, since=since, until=until)
    rows = [
        (
            item.movement_id,
            item.type_code,
            item.on.isoformat(),
            f"{item.delta:+d}",
            item.actor_name,
            item.note or "-",
        )
        for item in reading.adjustments
    ]
    lines = list(table(("MOVEMENT", "TYPE", "DAY", "DELTA", "SIGNED BY", "WHY"), rows))
    if not rows:
        lines.append(
            f"no adjustment was written between {since.isoformat()} and {until.isoformat()}"
        )
    else:
        lines.append("")
        lines.append(
            f"{len(rows)} adjustment(s), {reading.delta:+d} container(s) on the book over "
            f"{since.isoformat()}..{until.isoformat()}"
        )
    payload = reading.payload()
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("movement", "type", "day", "delta", "actor", "note"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
