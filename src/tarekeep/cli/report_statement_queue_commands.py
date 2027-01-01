"""Where each customer's paperwork stands."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.output import yes_no
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.statement_queue import statement_queue


@reports.command("statement-queue")
@click.option(
    "--waiting-only",
    "waiting_only",
    is_flag=True,
    help="Only the customers whose current statement has not gone out.",
)
@csv_option
@click.pass_obj
def statement_queue_report(context: AppContext, waiting_only: bool, out_path: str | None) -> None:
    """Each trading customer's current statement, whether it went out, and how long it waited."""
    found = statement_queue(context.database.connection, today=context.clock.now().date())
    if waiting_only:
        found = [item for item in found if not item.delivered and item.statements]
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.statements),
            "-" if item.last_period_end is None else item.last_period_end.isoformat(),
            yes_no(item.delivered),
            str(item.days_waiting),
        )
        for item in found
    ]
    waiting = sum(1 for item in found if not item.delivered and item.statements)
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "ISSUED", "LAST PERIOD", "HANDED OVER", "WAITING"),
        csv_headers=("party", "name", "issued", "last_period", "handed_over", "waiting"),
        closing=(
            f"{waiting} customer(s) waiting on their current statement"
            if waiting
            else "every trading customer is up to date on paperwork",
        ),
        payload={
            "parties": [item.payload() for item in found],
            "count": len(found),
            "waiting": waiting,
        },
    )
