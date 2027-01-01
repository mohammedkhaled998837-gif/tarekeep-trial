"""One page for the deposit: what moved and what it left behind."""

from __future__ import annotations

import sys
from datetime import date

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.deposit_summary import deposit_summary
from tarekeep.money import format_cents


@reports.command("deposit-summary")
@click.option("--since", "since_text", default=None, help="First day; the month so far by default.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.pass_obj
def deposit_summary_report(
    context: AppContext, since_text: str | None, until_text: str | None
) -> None:
    """The deposit charged, collected and held over a period, and the gap it left."""
    until = day_or_today(context, until_text, field="until")
    since = (
        date(until.year, until.month, 1)
        if since_text is None
        else parse_iso_date(since_text, field="since")
    )
    refuse_backwards(since, until)
    reading = deposit_summary(context.database.connection, since=since, until=until)
    lines = [
        f"period     {since.isoformat()}..{until.isoformat()}",
        f"charged    {format_cents(reading.charged_cents)}",
        f"collected  {format_cents(reading.collected_cents)}",
        f"refunded   {format_cents(reading.refunded_cents)}",
        f"moved      {format_cents(reading.net_moved_cents)}",
        f"forfeited  {format_cents(reading.forfeited_cents)}",
        f"held       {format_cents(reading.held_cents)}",
        f"owed       {format_cents(reading.owed_cents)}",
        f"gap        {format_cents(reading.gap_cents)}",
    ]
    emit(
        Report(payload={"summary": reading.payload()}, lines=tuple(lines)),
        as_json=context.as_json,
        out=sys.stdout,
    )
