"""What went out and when: the statement handovers, read across the whole depot."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import trailing_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.statement_delivery import between


@reports.command("handovers")
@click.option(
    "--since", "since_text", default=None, help="First day to read; a week back by default."
)
@click.option("--until", "until_text", default=None, help="Last day to read; today by default.")
@csv_option
@click.pass_obj
def handovers(
    context: AppContext, since_text: str | None, until_text: str | None, out_path: str | None
) -> None:
    """Every statement handed to a customer over a stretch of days."""
    connection = context.database.connection
    since, until = trailing_period(context, since_text, until_text, days=7)
    found = between(connection, since=since, until=until)
    rows = [
        (
            item.delivered_on.isoformat(),
            item.party_code,
            f"{item.period_start.isoformat()}..{item.period_end.isoformat()}",
            item.method,
            item.recipient or "-",
            item.recorded_by,
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("WHEN", "PARTY", "PERIOD", "HOW", "TO WHOM", "RECORDED BY"),
        csv_headers=("when", "party", "period", "how", "to_whom", "recorded_by"),
        closing=(
            f"{len(found)} statement(s) handed over between {since} and {until}"
            if found
            else f"nothing was handed over between {since.isoformat()} and {until.isoformat()}",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "deliveries": [item.payload() for item in found],
            "count": len(found),
        },
    )
