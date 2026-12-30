"""When each customer first took stock out."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.first_issues import first_issues
from tarekeep.money import format_cents


@reports.command("first-issues")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def first_issue_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Customers whose first issue fell in the period, the newest first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = first_issues(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            item.first_on.isoformat(),
            str(item.days_trading(until)),
            str(item.quantity_out),
            format_cents(item.value_cents),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "FIRST ISSUE", "DAYS", "OUT", "DEPOSIT"), rows))
    if not rows:
        lines.append("no customer took stock out for the first time in the period")
    else:
        lines.append("")
        lines.append(
            f"{len(found)} customer(s) started trading over "
            f"{since.isoformat()}..{until.isoformat()}"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "count": len(found),
        "parties": [item.payload(until) for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "first_issue", "days", "quantity_out", "deposit"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
