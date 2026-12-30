"""Duplicate customers folded into one."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.merge_trail import merge_trail


@reports.command("merge-trail")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def merge_trail_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Merges recorded in the period, the newest first, with the code that disappeared."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = merge_trail(context.database.connection, since=since, until=until)
    rows = [
        (
            item.source_code,
            item.source_name,
            item.target_code,
            item.on.isoformat(),
            item.actor_name,
        )
        for item in found
    ]
    lines = list(table(("FOLDED IN", "NAME", "INTO", "DAY", "BY"), rows))
    if not rows:
        lines.append(f"no customer was merged between {since.isoformat()} and {until.isoformat()}")
    else:
        lines.append("")
        lines.append(f"{len(found)} merge(s) over {since.isoformat()}..{until.isoformat()}")
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "count": len(found),
        "merges": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("source", "source_name", "target", "day", "actor"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
