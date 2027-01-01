"""How long the deposit in hand would take to pay back."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.refund_runway import refund_runways
from tarekeep.money import format_cents


@reports.command("refund-runway")
@period_options("First day refunds are counted from.")
@csv_option
@click.pass_obj
def refund_runway_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Deposit held per customer against the refund pace, the shortest runway first."""
    since, until = report_period(context, since_text, until_text)
    found = refund_runways(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            format_cents(item.held_cents),
            format_cents(item.refunded_cents),
            format_cents(item.pace_cents),
            str(item.runway_days) if item.runway_days is not None else "-",
        )
        for item in found
    ]
    shortest = found[0] if found else None
    if shortest is None or shortest.runway_days is None:
        summary = f"{len(found)} customer(s) hold deposit, none of them refunding yet"
    else:
        summary = (
            f"{len(found)} customer(s), {shortest.party_code} the shortest runway at "
            f"{shortest.runway_days} day(s)"
        )
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "HELD", "REFUNDED", "PER DAY", "RUNWAY DAYS"),
        csv_headers=("party", "name", "held", "refunded", "pace", "runway_days"),
        empty=(f"nothing was held or refunded between {since.isoformat()} and {until.isoformat()}"),
        closing=(summary,),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "shortest_days": found[0].runway_days if found else None,
            "parties": [item.payload() for item in found],
        },
    )
