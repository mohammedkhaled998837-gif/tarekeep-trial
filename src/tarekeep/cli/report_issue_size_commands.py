"""How big a handful each customer takes at a time."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.issue_size import issue_sizes


@reports.command("issue-size")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def issue_size_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Containers per issue per customer over the period, the biggest handful first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = issue_sizes(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.issues),
            str(item.quantity),
            f"{item.average:.1f}",
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "ISSUES", "CONTAINERS", "PER ISSUE"), rows))
    if not rows:
        lines.append(f"nothing was issued between {since.isoformat()} and {until.isoformat()}")
    else:
        lines.append("")
        lines.append(
            f"{sum(i.issues for i in found)} issue(s) of "
            f"{sum(i.quantity for i in found)} container(s) over "
            f"{since.isoformat()}..{until.isoformat()}"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "parties": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "issues", "quantity", "per_issue"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
