"""What the posted counts found, container type by container type."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.count_variance import variance_by_type


@reports.command("count-variance")
@click.option("--since", "since_text", required=True, help="First day the counts were posted.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def count_variance_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """What the posted counts found against the ledger, per container type."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = variance_by_type(context.database.connection, since=since, until=until)
    rows = [
        (
            item.type_code,
            item.type_name,
            str(item.sessions),
            str(item.expected),
            str(item.counted),
            f"{item.variance:+d}",
        )
        for item in found
    ]
    lines = list(table(("TYPE", "NAME", "COUNTS", "EXPECTED", "COUNTED", "VARIANCE"), rows))
    if not rows:
        lines.append(f"no count was posted between {since.isoformat()} and {until.isoformat()}")
    else:
        lines.append("")
        lines.append(
            f"{sum(item.variance for item in found):+d} container(s) against the ledger "
            f"over {since.isoformat()}..{until.isoformat()}"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "variance": sum(item.variance for item in found),
        "types": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("type", "name", "sessions", "expected", "counted", "variance"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
