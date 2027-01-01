"""Deposit prices that moved in a period."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import from_to
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.rate_changes import rate_changes
from tarekeep.money import format_cents


@reports.command("rate-changes")
@click.option("--from", "from_text", required=True, help="First day of the period.")
@click.option("--to", "to_text", required=True, help="Last day of the period.")
@csv_option
@click.pass_obj
def rate_changes_report(
    context: AppContext, from_text: str, to_text: str, out_path: str | None
) -> None:
    """Every deposit price that took effect in the period, with what was issued at it."""
    since, until = from_to(from_text, to_text)
    found = rate_changes(context.database.connection, since=since, until=until)
    rows = [
        (
            item.type_code,
            item.effective_from.isoformat(),
            "-" if item.previous_cents is None else format_cents(item.previous_cents),
            format_cents(item.new_cents),
            format_cents(item.change_cents),
            str(item.issued_after),
            str(item.quantity_after),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("TYPE", "FROM", "WAS", "NOW", "MOVED", "LOTS", "CONTAINERS"),
        csv_headers=("type", "from", "was", "now", "moved", "lots", "containers"),
        closing=(
            f"{len(found)} price(s) changed in the period"
            if found
            else "no deposit price changed in the period",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "changes": [item.payload() for item in found],
            "count": len(found),
        },
    )
