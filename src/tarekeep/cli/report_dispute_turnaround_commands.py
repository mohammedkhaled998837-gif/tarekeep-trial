"""How long a customer waits for an answer on a statement."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.dispute_turnaround import dispute_turnaround


@reports.command("dispute-turnaround")
@click.option("--since", "since_text", required=True, help="First day a dispute was decided.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def dispute_turnaround_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """How long each customer waited for an answer, the slowest first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = dispute_turnaround(context.database.connection, since=since, until=until)
    rows = [
        (item.party_code, item.party_name, str(item.decided), f"{item.average_days:.1f}")
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "DECIDED", "AVERAGE DAYS"), rows))
    if not rows:
        lines.append(f"no dispute was decided between {since.isoformat()} and {until.isoformat()}")
    else:
        decided = sum(item.decided for item in found)
        waited = sum(item.total_days for item in found)
        lines.append("")
        lines.append(f"{decided} decision(s) waited {waited / decided:.1f} day(s) on average")
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "decided": sum(item.decided for item in found),
        "parties": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "decided", "average_days"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
