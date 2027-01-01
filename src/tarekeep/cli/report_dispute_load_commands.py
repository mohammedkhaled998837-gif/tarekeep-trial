"""Disputes still open, and how long a customer has waited."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.dispute_load import open_disputes
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@reports.command("dispute-load")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=0,
    show_default=True,
    help="Only disputes open at least this many days.",
)
@csv_option
@click.pass_obj
def dispute_load_report(context: AppContext, over_days: int, out_path: str | None) -> None:
    """Every open dispute, the oldest first, with the money behind the statement."""
    if over_days < 0:
        raise InputError("over-days cannot be negative", code="input.negative_days")
    found = open_disputes(
        context.database.connection, today=context.clock.now().date(), over_days=over_days
    )
    rows = [
        (
            item.dispute_id,
            item.party_code,
            item.statement_id,
            item.raised_on.isoformat(),
            str(item.days_open),
            format_cents(item.closing_cents),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("DISPUTE", "PARTY", "STATEMENT", "RAISED", "DAYS OPEN", "VALUE"),
        csv_headers=("dispute", "party", "statement", "raised", "days_open", "value"),
        closing=(
            f"{len(found)} dispute(s) open over "
            f"{format_cents(sum(i.closing_cents for i in found))} "
            f"of statements"
            if found
            else "no dispute is waiting for a decision",
        ),
        payload={
            "disputes": [item.payload() for item in found],
            "count": len(found),
            "closing_cents": sum(item.closing_cents for item in found),
        },
    )
