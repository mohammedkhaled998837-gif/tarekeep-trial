"""Which customers a period's statements never reached."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import from_to
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.statement_coverage import uncovered_parties


@reports.command("statement-coverage")
@click.option("--from", "from_text", required=True, help="First day of the period.")
@click.option("--to", "to_text", required=True, help="Last day of the period.")
@csv_option
@click.pass_obj
def statement_coverage(
    context: AppContext, from_text: str, to_text: str, out_path: str | None
) -> None:
    """The customers who traded in a period and have no statement covering it."""
    period_start, period_end = from_to(from_text, to_text)
    found = uncovered_parties(
        context.database.connection, period_start=period_start, period_end=period_end
    )
    rows = [
        (item.party_code, item.party_name, str(item.movements), str(item.quantity))
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "MOVEMENTS", "CONTAINERS"),
        csv_headers=("party", "name", "movements", "containers"),
        closing=(
            f"{len(found)} customer(s) traded in the period with no statement covering it"
            if found
            else "every customer who traded in the period has a statement for it",
        ),
        payload={
            "since": period_start.isoformat(),
            "until": period_end.isoformat(),
            "parties": [item.payload() for item in found],
            "count": len(found),
        },
    )
