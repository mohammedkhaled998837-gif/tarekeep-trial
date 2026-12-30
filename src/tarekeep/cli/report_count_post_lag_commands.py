"""How long a count sits between closing and being posted."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.count_post_lag import count_post_lags


@reports.command("count-post-lag")
@click.option("--since", "since_text", required=True, help="First day a count was posted.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def count_post_lag_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Counts posted in the period, the longest wait between closing and posting first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = count_post_lags(context.database.connection, since=since, until=until)
    rows = [
        (
            item.session_id,
            item.where,
            item.closed_on.isoformat(),
            item.posted_on.isoformat(),
            str(item.days),
        )
        for item in found
    ]
    lines = list(table(("SESSION", "WHERE", "CLOSED", "POSTED", "DAYS"), rows))
    if not rows:
        lines.append(f"no count was posted between {since.isoformat()} and {until.isoformat()}")
    else:
        lines.append("")
        lines.append(
            f"{len(found)} count(s), {found[0].days} day(s) the longest wait before posting"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "count": len(found),
        "longest_days": found[0].days if found else 0,
        "counts": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("session", "where", "closed_on", "posted_on", "days"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
