"""What the counts found, month after month, in money."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import months_option, trend_end, trend_until
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.count_value_trend import DEFAULT_MONTHS, count_value_trend
from tarekeep.money import format_cents


@reports.command("count-value-trend")
@months_option(DEFAULT_MONTHS)
@trend_until
@csv_option
@click.pass_obj
def count_value_trend_report(
    context: AppContext, months: int, until_text: str | None, out_path: str | None
) -> None:
    """Posted count variances at each of the last months, the newest first."""
    until = trend_end(context, until_text, months)
    found = count_value_trend(context.database.connection, until=until, months=months)
    rows = [
        (
            item.month,
            str(item.lines),
            format_cents(item.short_cents),
            format_cents(item.long_cents),
            format_cents(item.net_cents),
        )
        for item in found
    ]
    lines = []
    charged = [item for item in found if item.lines]
    if not charged:
        lines.append(f"no count variance was posted in the last {months} month(s)")
    else:
        worst = min(charged, key=lambda item: item.net_cents)
        lines.append("")
        lines.append(f"worst month: {worst.month} at {format_cents(worst.net_cents)}")
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("MONTH", "LINES", "SHORT", "LONG", "NET"),
        csv_headers=("month", "lines", "short", "long", "net"),
        footer=lines,
        payload={
            "until": until.isoformat(),
            "months": months,
            "points": [item.payload() for item in found],
        },
    )
