"""Who the deposit money moved for in a period."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.cash_flow import cash_flow
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@reports.command("cash-flow")
@period_options("First day of the period.")
@click.option("--limit", type=int, default=20, show_default=True, help="How many to list.")
@csv_option
@click.pass_obj
def cash_flow_report(
    context: AppContext,
    since_text: str,
    until_text: str | None,
    limit: int,
    out_path: str | None,
) -> None:
    """The parties that moved the most deposit money in the period, biggest first."""
    if limit < 0:
        raise InputError("limit cannot be negative", code="input.limit_negative")
    since, until = report_period(context, since_text, until_text)
    found = cash_flow(context.database.connection, since=since, until=until, limit=limit)
    rows = [
        (
            item.party_code,
            item.party_name,
            format_cents(item.collected_cents),
            format_cents(item.refunded_cents),
            format_cents(item.net_cents),
            str(item.receipts),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "IN", "BACK", "NET", "RECEIPTS"),
        csv_headers=("party", "name", "in", "back", "net", "receipts"),
        closing=(
            f"{len(found)} customer(s) moved "
            f"{format_cents(sum(i.collected_cents for i in found))} in "
            f"and {format_cents(sum(i.refunded_cents for i in found))} back"
            if found
            else f"no deposit money moved between {since.isoformat()} and {until.isoformat()}",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "parties": [item.payload() for item in found],
            "count": len(found),
        },
    )
