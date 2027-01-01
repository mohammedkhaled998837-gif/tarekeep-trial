"""Whether the crates left on the day the customer promised."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.pickup_accuracy import pickup_accuracy


@reports.command("pickup-accuracy")
@period_options("First day a promise was kept.")
@csv_option
@click.pass_obj
def pickup_accuracy_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Promises kept in the period, per customer, the latest collectors first."""
    since, until = report_period(context, since_text, until_text)
    found = pickup_accuracy(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.kept),
            str(item.on_time),
            f"{item.share_on_time * 100:.0f}%",
            str(item.total_late_days),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "KEPT", "ON TIME", "ON TIME %", "LATE DAYS"),
        csv_headers=("party", "name", "kept", "on_time", "share_on_time", "late_days"),
        empty=f"no promise was kept between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{sum(i.kept for i in found)} promise(s) kept, "
            f"{sum(i.on_time for i in found)} on the day promised",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "kept": sum(item.kept for item in found),
            "on_time": sum(item.on_time for item in found),
            "parties": [item.payload() for item in found],
        },
    )
