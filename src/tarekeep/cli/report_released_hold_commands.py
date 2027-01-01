"""Stock that came back into the pool because a promise let go."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.released_holds import released_holds


@reports.command("released-holds")
@period_options("First day a hold let go.")
@csv_option
@click.pass_obj
def released_hold_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Promises cancelled or lapsed in the period, per customer, the most stock first."""
    since, until = report_period(context, since_text, until_text)
    found = released_holds(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.released),
            str(item.quantity),
            str(item.cancelled),
            str(item.lapsed),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "PROMISES", "STOCK", "CANCELLED", "LAPSED"),
        csv_headers=("party", "name", "released", "quantity", "cancelled", "lapsed"),
        empty=f"no hold let go between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{len(found)} customer(s) let go of {sum(i.quantity for i in found)} "
            f"container(s) over {since.isoformat()}..{until.isoformat()}",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "quantity": sum(item.quantity for item in found),
            "parties": [item.payload() for item in found],
        },
    )
