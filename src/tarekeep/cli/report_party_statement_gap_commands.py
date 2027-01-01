"""Customers whose movements never got a statement."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.party_statement_gap import statement_gaps


@reports.command("party-statement-gap")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def party_statement_gap_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Customers whose stock moved in the period with no statement over it, the busiest first."""
    since, until = report_period(context, since_text, until_text)
    found = statement_gaps(context.database.connection, since=since, until=until)
    rows = [
        (item.party_code, item.party_name, str(item.movements), str(item.quantity))
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "MOVEMENTS", "QUANTITY"),
        csv_headers=("party", "name", "movements", "quantity"),
        empty=(
            f"every customer who moved stock between {since.isoformat()} and "
            f"{until.isoformat()} has a statement over those days"
        ),
        closing=(
            f"{len(found)} customer(s) with {sum(item.movements for item in found)} movement(s) "
            "nobody was told about",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "parties": len(found),
            "movements": sum(item.movements for item in found),
            "gaps": [item.payload() for item in found],
        },
    )
