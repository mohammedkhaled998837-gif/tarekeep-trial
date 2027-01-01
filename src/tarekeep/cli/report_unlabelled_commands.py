"""Customers holding stock with no label on them."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.unlabelled import unlabelled_holders
from tarekeep.money import format_cents


@reports.command("unlabelled")
@csv_option
@click.pass_obj
def unlabelled_report(context: AppContext, out_path: str | None) -> None:
    """Customers holding stock with no label, the biggest holder first."""
    found = unlabelled_holders(context.database.connection)
    rows = [
        (item.party_code, item.party_name, str(item.quantity), format_cents(item.value_cents))
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "CONTAINERS", "DEPOSIT"),
        csv_headers=("party", "name", "containers", "deposit"),
        empty="every customer holding stock carries a label",
        closing=(
            f"{len(found)} unlabelled customer(s) hold "
            f"{sum(i.quantity for i in found)} container(s), "
            f"{format_cents(sum(i.value_cents for i in found))} of deposit",
        ),
        payload={
            "count": len(found),
            "quantity": sum(item.quantity for item in found),
            "value_cents": sum(item.value_cents for item in found),
            "parties": [item.payload() for item in found],
        },
    )
