"""Promises whose hold runs out soon."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.holds_due import holds_due


@reports.command("holds-due")
@click.option(
    "--within-days",
    "within_days",
    type=int,
    default=7,
    show_default=True,
    help="How many days ahead to look for a hold running out.",
)
@click.option("--as-of", "as_of_text", default=None, help="The day to read from; today.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def holds_due_report(
    context: AppContext, within_days: int, as_of_text: str | None, out_path: str | None
) -> None:
    """Open promises whose hold lapses within the window, the soonest first."""
    on = day_or_today(context, as_of_text, field="as-of")
    found = holds_due(context.database.connection, on=on, within_days=within_days)
    rows = [
        (
            hold.party_code,
            hold.type_code,
            str(hold.quantity),
            hold.expires_on.isoformat(),
            str(hold.days_left(on)),
        )
        for hold in found
    ]
    lines = list(table(("PARTY", "TYPE", "QTY", "HOLD UNTIL", "DAYS LEFT"), rows))
    if not rows:
        lines.append(f"no hold lapses in the next {within_days} day(s) from {on.isoformat()}")
    else:
        lapsed = [hold for hold in found if hold.days_left(on) < 0]
        lines.append("")
        lines.append(
            f"{len(found)} hold(s) to watch, {sum(hold.quantity for hold in found)} "
            f"container(s), {len(lapsed)} already lapsed"
        )
    payload: dict[str, object] = {
        "as_of": on.isoformat(),
        "within_days": within_days,
        "count": len(found),
        "quantity": sum(hold.quantity for hold in found),
        "holds": [hold.payload(on) for hold in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "type", "quantity", "hold_until", "days_left"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
