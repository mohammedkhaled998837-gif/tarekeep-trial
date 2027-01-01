"""Customers who opened an account in a period."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.new_parties import new_parties
from tarekeep.money import format_cents


@reports.command("new-parties")
@period_options("First day an account was opened.")
@csv_option
@click.pass_obj
def new_party_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Accounts opened in the period, with what they hold now, the biggest first."""
    since, until = report_period(context, since_text, until_text)
    found = new_parties(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            item.role,
            item.opened_on.isoformat(),
            str(item.movements),
            str(item.quantity_out),
            format_cents(item.value_cents),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "ROLE", "OPENED", "MOVEMENTS", "OUT", "DEPOSIT"),
        csv_headers=("party", "name", "role", "opened", "movements", "quantity_out", "deposit"),
        empty=f"no account was opened between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{len(found)} account(s) opened, {sum(i.quantity_out for i in found)} container(s) "
            f"out, {format_cents(sum(i.value_cents for i in found))} of deposit",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "value_cents": sum(item.value_cents for item in found),
            "parties": [item.payload() for item in found],
        },
    )
