"""Whether the deposit charged in a period was actually collected."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.output import Report, emit
from tarekeep.cli.report_commands import reports
from tarekeep.domain.collection_rate import collection_rate
from tarekeep.money import format_cents


@reports.command("collection-rate")
@period_options("First day of the period.")
@click.pass_obj
def collection_rate_report(context: AppContext, since_text: str, until_text: str | None) -> None:
    """Deposit charged over a period against the cash that came in over it."""
    since, until = report_period(context, since_text, until_text)
    reading = collection_rate(context.database.connection, since=since, until=until)
    covered = f"{reading.rate * 100:.1f}% of the period's charge"
    if reading.charged_cents < 0:
        covered = "no new charge; corrections of earlier dockets took some back"
    lines = [
        f"charged    {format_cents(reading.charged_cents)} "
        f"over {reading.parties_charged} customer(s)",
        f"collected  {format_cents(reading.collected_cents)} "
        f"from {reading.parties_paid} customer(s)",
        f"refunded   {format_cents(reading.refunded_cents)}",
        f"net        {format_cents(reading.net_collected_cents)}",
        f"covered    {covered}",
    ]
    emit(
        Report(payload={"collection": reading.payload()}, lines=tuple(lines)),
        as_json=context.as_json,
        out=sys.stdout,
    )
