"""Whether the deposit charged in a period was actually collected."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.collection_rate import collection_rate
from tarekeep.money import format_cents


@reports.command("collection-rate")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.pass_obj
def collection_rate_report(context: AppContext, since_text: str, until_text: str | None) -> None:
    """Deposit charged over a period against the cash that came in over it."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    reading = collection_rate(context.database.connection, since=since, until=until)
    lines = [
        f"charged    {format_cents(reading.charged_cents)} "
        f"over {reading.parties_charged} customer(s)",
        f"collected  {format_cents(reading.collected_cents)} "
        f"from {reading.parties_paid} customer(s)",
        f"refunded   {format_cents(reading.refunded_cents)}",
        f"net        {format_cents(reading.net_collected_cents)}",
        f"covered    {reading.rate * 100:.1f}% of the period's charge",
    ]
    emit(
        Report(payload={"collection": reading.payload()}, lines=tuple(lines)),
        as_json=context.as_json,
        out=sys.stdout,
    )
