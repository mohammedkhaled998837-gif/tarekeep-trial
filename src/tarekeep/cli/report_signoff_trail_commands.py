"""Who signed off what in a period."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.signoff_trail import signoff_trail


@reports.command("signoff-trail")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def signoff_trail_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """What each actor posted, issued, closed or reopened in the period."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = signoff_trail(context.database.connection, since=since, until=until)
    labels = sorted({label for item in found for label in item.counts})
    rows = [
        (
            item.actor_name,
            item.role,
            *[str(item.counts.get(label, 0)) for label in labels],
            str(item.total),
        )
        for item in found
    ]
    lines = list(table(("ACTOR", "ROLE", *labels, "TOTAL"), rows))
    if not rows:
        lines.append(
            f"nobody signed anything off between {since.isoformat()} and {until.isoformat()}"
        )
    else:
        lines.append("")
        lines.append(
            f"{len(found)} actor(s), {sum(item.total for item in found)} sign-off(s) over "
            f"{since.isoformat()}..{until.isoformat()}"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "labels": labels,
        "actors": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("actor", "role", *labels, "total"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
