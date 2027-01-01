"""How often each customer actually pays."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.settlement_cadence import settlement_cadence


@reports.command("settlement-cadence")
@click.option(
    "--minimum",
    type=int,
    default=2,
    show_default=True,
    help="How many receipts a customer needs before a rhythm can be read.",
)
@click.option("--as-of", "as_of_text", default=None, help="The day to count back from; today.")
@csv_option
@click.pass_obj
def settlement_cadence_report(
    context: AppContext, minimum: int, as_of_text: str | None, out_path: str | None
) -> None:
    """Each paying customer's average gap between receipts, the slowest payer first."""
    on = day_or_today(context, as_of_text, field="as-of")
    found = settlement_cadence(context.database.connection, on=on, minimum=minimum)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.receipts),
            item.last_on.isoformat(),
            f"{item.average_gap_days:.1f}",
            str(item.days_since_last(on)),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "RECEIPTS", "LAST PAID", "GAP DAYS", "SINCE"),
        csv_headers=("party", "name", "receipts", "last_paid", "gap_days", "days_since"),
        empty=f"no customer has {minimum} receipt(s) on the book",
        closing=(f"{len(found)} paying customer(s) as of {on.isoformat()}",),
        payload={
            "as_of": on.isoformat(),
            "minimum": minimum,
            "count": len(found),
            "parties": [item.payload(on) for item in found],
        },
    )
