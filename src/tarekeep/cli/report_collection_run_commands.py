"""The list a collector works through."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.collection_run import NEVER_PAID, collection_run
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@reports.command("collection-run")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=0,
    show_default=True,
    help="Only the parties who have not paid for at least this many days.",
)
@csv_option
@click.pass_obj
def collection_run_report(context: AppContext, over_days: int, out_path: str | None) -> None:
    """Parties owing deposit, biggest gap first, with when they last paid."""
    if over_days < 0:
        raise InputError("over-days cannot be negative", code="input.negative_days")
    found = collection_run(
        context.database.connection, today=context.clock.now().date(), over_days=over_days
    )
    rows = [
        (
            item.party_code,
            item.party_name,
            format_cents(item.owed_cents),
            format_cents(item.cash_cents),
            format_cents(item.gap_cents),
            "-" if item.last_paid is None else item.last_paid.isoformat(),
            str(item.days_since) if item.days_since < NEVER_PAID else "never",
            item.phone or item.email or "-",
        )
        for item in found
    ]
    closing = [
        f"{len(found)} customer(s) to collect from, "
        f"{format_cents(sum(item.gap_cents for item in found))} in total"
        if found
        else "nobody owes deposit today"
    ]
    # A payment is refused for an account that is switched off, so say what comes first.
    closing.extend(
        f"{item.party_code} is switched off: parties activate {item.party_code} "
        "before the payment is booked"
        for item in found
        if not item.active
    )
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "OWED", "PAID", "GAP", "LAST PAID", "DAYS", "REACH"),
        csv_headers=("party", "name", "owed", "paid", "gap", "last_paid", "days", "reach"),
        closing=closing,
        payload={
            "parties": [item.payload() for item in found],
            "count": len(found),
            "gap_cents": sum(item.gap_cents for item in found),
        },
    )
