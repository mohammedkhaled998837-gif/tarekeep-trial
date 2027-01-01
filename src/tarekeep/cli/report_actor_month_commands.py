"""Who recorded what, month by month."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import months_option, trend_end, trend_until
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.actor_months import actor_months, month_signers


@reports.command("actor-months")
@months_option()
@trend_until
@csv_option
@click.pass_obj
def actor_months_report(
    context: AppContext, months: int, until_text: str | None, out_path: str | None
) -> None:
    """Changes each actor signed, month by month, the busiest month first."""
    until = trend_end(context, until_text, months)
    found = actor_months(context.database.connection, until=until, months=months)
    rows = [(item.month, item.actor_name, str(item.events)) for item in found]
    signers = month_signers(found)
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("MONTH", "ACTOR", "CHANGES"),
        csv_headers=("month", "actor", "events"),
        empty=f"nobody signed a change in the last {months} month(s)",
        closing=[
            f"{month.month}  {month.events} change(s) by {month.signers} person(s)"
            for month in signers
        ],
        payload={
            "until": until.isoformat(),
            "months": months,
            "months_totalled": [item.payload() for item in signers],
            "rows": [item.payload() for item in found],
        },
    )
