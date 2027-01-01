"""How far ahead customers make their promises."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.reservation_lead import reservation_leads


@reports.command("reservation-lead")
@period_options("First day a promise was made.")
@csv_option
@click.pass_obj
def reservation_lead_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Promises made in the period, the longest lead first."""
    since, until = report_period(context, since_text, until_text)
    found = reservation_leads(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.made_on.isoformat(),
            item.pickup_on.isoformat(),
            str(item.lead_days),
            str(item.quantity),
        )
        for item in found
    ]
    average = sum(item.lead_days for item in found) / len(found) if found else 0.0
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "MADE", "PICKUP", "LEAD DAYS", "QTY"),
        csv_headers=("party", "made_on", "pickup_on", "lead_days", "quantity"),
        empty=f"no promise was made between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{len(found)} promise(s), {average:.1f} day(s) ahead on average, "
            f"{found[0].lead_days} the longest",
        )
        if found
        else (),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "leads": [item.payload() for item in found],
        },
    )
