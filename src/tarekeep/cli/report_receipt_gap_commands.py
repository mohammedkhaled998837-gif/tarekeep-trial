"""Deposit money written down without a receipt number."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.receipt_gaps import receipt_gaps
from tarekeep.money import format_cents, parse_cents


@reports.command("receipt-gaps")
@period_options("First day of the period.")
@click.option(
    "--min",
    "min_text",
    default="0.00",
    show_default=True,
    help="Only the settlements of at least this much.",
)
@csv_option
@click.pass_obj
def receipt_gap_report(
    context: AppContext,
    since_text: str,
    until_text: str | None,
    min_text: str,
    out_path: str | None,
) -> None:
    """Deposit money written down in the period with no receipt to check it against."""
    since, until = report_period(context, since_text, until_text)
    floor = parse_cents(min_text, field="min")
    reading = receipt_gaps(context.database.connection, since=since, until=until)
    kept = tuple(gap for gap in reading.gaps if gap.amount_cents >= floor)
    rows = [
        (
            gap.party_code,
            gap.party_name,
            gap.kind,
            format_cents(gap.amount_cents),
            gap.occurred_on.isoformat(),
            str(gap.age_days(until)),
            gap.note or "-",
        )
        for gap in kept
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "KIND", "AMOUNT", "DAY", "DAYS", "NOTE"),
        csv_headers=("party", "name", "kind", "amount", "day", "days", "note"),
        empty=(
            f"every one of the {reading.total_count} settlement(s) between "
            f"{since.isoformat()} and {until.isoformat()} carries a receipt"
        ),
        closing=(
            f"{len(kept)} of {reading.total_count} settlement(s) unreferenced, "
            f"{format_cents(sum(gap.amount_cents for gap in kept))} of "
            f"{format_cents(reading.total_cents)}",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "settlements": reading.total_count,
            "settled_cents": reading.total_cents,
            "gap_count": len(kept),
            "gap_cents": sum(gap.amount_cents for gap in kept),
            "gaps": [gap.payload(until) for gap in kept],
        },
    )
