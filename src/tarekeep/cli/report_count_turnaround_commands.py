"""How long a count stays open from the first line to the close."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.count_turnaround import count_stretches


@reports.command("count-turnaround")
@click.option("--since", "since_text", required=True, help="First day a count was closed.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def count_turnaround_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Counts closed in the period, the longest stretch from opening to closing first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = count_stretches(context.database.connection, since=since, until=until)
    rows = [
        (
            item.session_id,
            item.where,
            item.opened_on.isoformat(),
            item.closed_on.isoformat(),
            str(item.days),
        )
        for item in found
    ]
    lines = list(table(("SESSION", "WHERE", "OPENED", "CLOSED", "DAYS"), rows))
    if not rows:
        lines.append(f"no count was closed between {since.isoformat()} and {until.isoformat()}")
    else:
        average = sum(item.days for item in found) / len(found)
        lines.append("")
        lines.append(
            f"{len(found)} count(s) closed, {found[0].days} day(s) the longest stretch, "
            f"{average:.1f} on average"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "count": len(found),
        "longest_days": found[0].days if found else 0,
        "average_days": (sum(item.days for item in found) / len(found)) if found else 0.0,
        "counts": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("session", "where", "opened_on", "closed_on", "days"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
