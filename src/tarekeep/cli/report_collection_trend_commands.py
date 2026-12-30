"""Whether the depot is collecting as fast as it charges, month by month."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, require_months
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.collection_trend import DEFAULT_MONTHS, collection_trend
from tarekeep.money import format_cents


@reports.command("collection-trend")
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
def collection_trend_report(
    context: AppContext, months: int, until_text: str | None, out_path: str | None
) -> None:
    """Deposit charged against cash collected at each of the last month ends."""
    until = day_or_today(context, until_text, field="until")
    require_months(months)
    found = collection_trend(context.database.connection, until=until, months=months)
    rows = [
        (
            item.month,
            format_cents(item.charged_cents),
            format_cents(item.collected_cents),
            format_cents(item.refunded_cents),
            f"{item.rate:.0%}",
        )
        for item in found
    ]
    lines = list(table(("MONTH", "CHARGED", "COLLECTED", "REFUNDED", "RATE"), rows))
    charged_months = [item for item in found if item.charged_cents > 0]
    if not charged_months:
        lines.append(f"no deposit was charged or collected in the last {months} month(s)")
    else:
        worst = min(charged_months, key=lambda item: item.rate)
        lines.append("")
        lines.append(f"weakest month: {worst.month} at {worst.rate:.0%}")
    payload: dict[str, object] = {
        "until": until.isoformat(),
        "months": months,
        "points": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("month", "charged", "collected", "refunded", "rate"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
