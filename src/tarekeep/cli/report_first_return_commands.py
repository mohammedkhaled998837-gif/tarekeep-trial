"""How long a customer kept the first stock they took."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.first_return import first_rounds


@reports.command("first-return")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def first_return_report(context: AppContext, out_path: str | None) -> None:
    """Customers that took stock and never brought any back, then the longest waits."""
    found = first_rounds(context.database.connection)
    rows = [
        (
            item.party_code,
            item.party_name,
            item.first_issue_on.isoformat(),
            "-" if item.first_return_on is None else item.first_return_on.isoformat(),
            "-" if item.days is None else str(item.days),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "FIRST ISSUE", "FIRST RETURN", "DAYS"), rows))
    if not rows:
        lines.append("no customer has been issued stock yet")
    else:
        never = [item for item in found if item.days is None]
        came_back = [item for item in found if item.days is not None]
        lines.append("")
        if never:
            lines.append(f"{len(never)} customer(s) have never brought anything back")
        if came_back:
            average = sum(item.days or 0 for item in came_back) // len(came_back)
            lines.append(f"{len(came_back)} customer(s) came back, {average} day(s) on average")
    payload: dict[str, object] = {
        "never_returned": sum(1 for item in found if item.days is None),
        "rows": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "first_issue", "first_return", "days"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
