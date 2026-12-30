"""What each type took in, sent out and lost over a period."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.type_flow import type_flow


@reports.command("type-flow")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def type_flow_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """In, out, back and gone per container type over the period."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = type_flow(context.database.connection, since=since, until=until)
    rows = [
        (
            item.type_code,
            item.type_name,
            str(item.came_in),
            str(item.went_out),
            str(item.came_back),
            str(item.left),
            f"{item.net:+d}",
        )
        for item in found
    ]
    lines = list(table(("TYPE", "NAME", "IN", "OUT", "BACK", "GONE", "NET"), rows))
    if not rows:
        lines.append(f"nothing moved between {since.isoformat()} and {until.isoformat()}")
    else:
        lines.append("")
        lines.append(f"{len(found)} type(s) moved over {since.isoformat()}..{until.isoformat()}")
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "types": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("type", "name", "came_in", "went_out", "came_back", "left", "net"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
