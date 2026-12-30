"""What the counts found, month after month, in money."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, require_months
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.count_value_trend import DEFAULT_MONTHS, count_value_trend
from tarekeep.money import format_cents


@reports.command("count-value-trend")
@click.option(
    "--months",
    "months",
    type=int,
    default=DEFAULT_MONTHS,
    show_default=True,
    help="How many months back to read.",
)
@click.option(
    "--until", "until_text", default=None, help="Day to read back from; today by default."
)
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def count_value_trend_report(
    context: AppContext, months: int, until_text: str | None, out_path: str | None
) -> None:
    """Posted count variances at each of the last months, the newest first."""
    until = day_or_today(context, until_text, field="until")
    require_months(months)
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
    lines = list(table(("MONTH", "LINES", "SHORT", "LONG", "NET"), rows))
    charged = [item for item in found if item.lines]
    if not charged:
        lines.append(f"no count variance was posted in the last {months} month(s)")
    else:
        worst = min(charged, key=lambda item: item.net_cents)
        lines.append("")
        lines.append(f"worst month: {worst.month} at {format_cents(worst.net_cents)}")
    payload: dict[str, object] = {
        "until": until.isoformat(),
        "months": months,
        "points": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("month", "lines", "short_cents", "long_cents", "net_cents"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
