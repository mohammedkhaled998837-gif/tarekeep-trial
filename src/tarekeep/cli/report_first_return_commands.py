"""How long a customer kept the first stock they took."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.first_return import first_rounds


@reports.command("first-return")
@csv_option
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
    never = [item for item in found if item.days is None]
    came_back = [item for item in found if item.days is not None]
    lines = []
    if never:
        lines.append(f"{len(never)} customer(s) have never brought anything back")
    if came_back:
        average = sum(item.days or 0 for item in came_back) // len(came_back)
        lines.append(f"{len(came_back)} customer(s) came back, {average} day(s) on average")
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "FIRST ISSUE", "FIRST RETURN", "DAYS"),
        csv_headers=("party", "name", "first_issue", "first_return", "days"),
        empty="no customer has been issued stock yet",
        closing=lines,
        payload={
            "never_returned": len(never),
            "rows": [item.payload() for item in found],
        },
    )
