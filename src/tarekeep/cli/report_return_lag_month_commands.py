"""How long the stock that came back had been out, month by month."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.return_lag_months import return_lag_months


@reports.command("return-lag-months")
@period_options("First day a return landed.")
@csv_option
@click.pass_obj
def return_lag_months_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Returns by month, with the average days the containers had been out."""
    since, until = report_period(context, since_text, until_text)
    found = return_lag_months(context.database.connection, since=since, until=until)
    rows = [
        (item.month, str(item.returns), str(item.quantity), str(item.average_days))
        for item in found
    ]
    quantity = sum(item.quantity for item in found)
    weighted = sum(item.average_days * item.quantity for item in found)
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("MONTH", "RETURNS", "CONTAINERS", "AVERAGE DAYS"),
        csv_headers=("month", "returns", "containers", "average_days"),
        empty=f"nothing came back between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{quantity} container(s) came back over {len(found)} month(s), "
            f"{0 if quantity == 0 else round(weighted / quantity)} day(s) on average",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "points": [item.payload() for item in found],
        },
    )
