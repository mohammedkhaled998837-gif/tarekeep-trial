"""Whether the depot is collecting as fast as it charges, month by month."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import months_option, trend_end, trend_until
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.collection_trend import DEFAULT_MONTHS, collection_trend
from tarekeep.money import format_cents


@reports.command("collection-trend")
@months_option(DEFAULT_MONTHS)
@trend_until
@csv_option
@click.pass_obj
def collection_trend_report(
    context: AppContext, months: int, until_text: str | None, out_path: str | None
) -> None:
    """Deposit charged against cash collected at each of the last month ends."""
    until = trend_end(context, until_text, months)
    found = collection_trend(context.database.connection, until=until, months=months)
    rows = [
        (
            item.month,
            format_cents(item.charged_cents),
            format_cents(item.collected_cents),
            format_cents(item.refunded_cents),
            "-" if item.charged_cents < 0 else f"{item.rate:.0%}",
        )
        for item in found
    ]
    lines = []
    charged_months = [item for item in found if item.charged_cents > 0]
    if not charged_months:
        lines.append(f"no deposit was charged or collected in the last {months} month(s)")
    else:
        worst = min(charged_months, key=lambda item: item.rate)
        lines.append("")
        lines.append(f"weakest month: {worst.month} at {worst.rate:.0%}")
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("MONTH", "CHARGED", "COLLECTED", "REFUNDED", "RATE"),
        csv_headers=("month", "charged", "collected", "refunded", "rate"),
        footer=lines,
        payload={
            "until": until.isoformat(),
            "months": months,
            "points": [item.payload() for item in found],
        },
    )
