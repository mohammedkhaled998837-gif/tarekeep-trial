"""Which clerk took which money."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.settlement_clerk import settlement_clerks
from tarekeep.money import format_cents


@reports.command("settlement-clerk")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def settlement_clerk_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Receipts in the period grouped by the actor who recorded them, the most receipts first."""
    since, until = report_period(context, since_text, until_text)
    found = settlement_clerks(context.database.connection, since=since, until=until)
    rows = [
        (
            item.actor_name,
            str(item.receipts),
            format_cents(item.collected_cents),
            format_cents(item.refunded_cents),
            format_cents(item.net_cents),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("ACTOR", "RECEIPTS", "TAKEN", "REFUNDED", "NET"),
        csv_headers=("actor", "receipts", "collected", "refunded", "net"),
        empty=f"no money moved between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{len(found)} actor(s), {format_cents(sum(item.net_cents for item in found))} net",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "receipts": sum(item.receipts for item in found),
            "net_cents": sum(item.net_cents for item in found),
            "actors": [item.payload() for item in found],
        },
    )
