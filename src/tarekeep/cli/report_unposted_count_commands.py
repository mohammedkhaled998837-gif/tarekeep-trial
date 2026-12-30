"""Counts that were opened and never posted."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.unposted_counts import unposted_counts


@reports.command("unposted-counts")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=None,
    help="Only the sessions that have been waiting at least this many days.",
)
@click.option("--as-of", "as_of_text", default=None, help="The day to age against; today.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def unposted_count_report(
    context: AppContext,
    over_days: int | None,
    as_of_text: str | None,
    out_path: str | None,
) -> None:
    """Count sessions the ledger is still waiting on, the oldest first."""
    on = day_or_today(context, as_of_text, field="as-of")
    found = [
        session
        for session in unposted_counts(context.database.connection)
        if over_days is None or session.age_days(on) >= over_days
    ]
    rows = [
        (
            session.session_id,
            session.where,
            session.status,
            session.opened_on.isoformat(),
            str(session.age_days(on)),
            str(session.lines),
            str(session.variance),
        )
        for session in found
    ]
    lines = list(table(("SESSION", "WHERE", "STATUS", "OPENED", "DAYS", "LINES", "VARIANCE"), rows))
    if not rows:
        lines.append("every count has been posted")
    else:
        lines.append("")
        lines.append(f"{len(found)} session(s) waiting on {on.isoformat()}")
    payload: dict[str, object] = {
        "as_of": on.isoformat(),
        "count": len(found),
        "variance": sum(session.variance for session in found),
        "sessions": [session.payload(on) for session in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("session", "where", "status", "opened", "days", "lines", "variance"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
