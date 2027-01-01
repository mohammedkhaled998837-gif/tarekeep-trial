"""How long after the crates came back the deposit went back."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.refund_gap import refund_gaps
from tarekeep.money import format_cents


@reports.command("refund-gap")
@period_options("First day a refund went out.")
@csv_option
@click.pass_obj
def refund_gap_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Refunds in the period against the return before them, the longest wait first."""
    since, until = report_period(context, since_text, until_text)
    found = refund_gaps(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.refunded_on.isoformat(),
            format_cents(item.amount_cents),
            "-" if item.last_return_on is None else item.last_return_on.isoformat(),
            "-" if item.days is None else str(item.days),
        )
        for item in found
    ]
    waited = [item.days for item in found if item.days is not None]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "REFUNDED", "AMOUNT", "LAST RETURN", "DAYS"),
        csv_headers=("party", "refunded_on", "amount", "last_return", "days"),
        empty=f"no refund went out between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{len(found)} refund(s), {format_cents(sum(i.amount_cents for i in found))}, "
            f"{max(waited) if waited else 0} day(s) the longest wait after a return",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "amount_cents": sum(item.amount_cents for item in found),
            "refunds": [item.payload() for item in found],
        },
    )
