"""Customers the depot cannot ring."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.contact_gaps import contact_gaps
from tarekeep.money import format_cents


@reports.command("contact-gaps")
@csv_option
@click.pass_obj
def contact_gaps_report(context: AppContext, out_path: str | None) -> None:
    """The customers holding something with no phone and no email on file."""
    found = contact_gaps(context.database.connection, on=context.clock.now().date())
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.containers_out),
            format_cents(item.value_cents),
            format_cents(item.cash_cents),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "OUT", "VALUE", "CASH"),
        csv_headers=("party", "name", "out", "value", "cash"),
        closing=(
            f"{len(found)} customer(s) holding stock or cash with no way to reach them"
            if found
            else "every customer holding something can be reached",
        ),
        payload={
            "parties": [item.payload() for item in found],
            "count": len(found),
        },
    )
