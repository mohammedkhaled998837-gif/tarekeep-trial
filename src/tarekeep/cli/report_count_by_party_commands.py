"""When each customer's site was last counted."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.count_by_party import count_by_party
from tarekeep.money import format_cents


@reports.command("count-sites")
@click.option("--as-of", "as_of_text", default=None, help="The day to age against; today.")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=None,
    help="Only the sites not counted for at least this many days.",
)
@csv_option
@click.pass_obj
def count_site_report(
    context: AppContext, as_of_text: str | None, over_days: int | None, out_path: str | None
) -> None:
    """Customer sites holding stock, the one counted longest ago first."""
    on = day_or_today(context, as_of_text, field="as-of")
    found = count_by_party(context.database.connection, on=on)
    if over_days is not None:
        found = tuple(
            item
            for item in found
            if item.days_since(on) is None or (item.days_since(on) or 0) >= over_days
        )
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.counts),
            "-" if item.last_counted_on is None else item.last_counted_on.isoformat(),
            "-" if item.days_since(on) is None else str(item.days_since(on)),
            str(item.quantity),
            format_cents(item.value_cents),
        )
        for item in found
    ]
    never = sum(1 for item in found if item.last_counted_on is None)
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "COUNTS", "LAST COUNTED", "DAYS", "OUT", "VALUE"),
        csv_headers=("party", "name", "counts", "last_counted", "days", "out", "value"),
        empty=f"no customer site is holding stock on {on.isoformat()}",
        closing=(f"{len(found)} site(s) holding stock, {never} never counted",),
        payload={
            "as_of": on.isoformat(),
            "count": len(found),
            "never_counted": never,
            "value_cents": sum(item.value_cents for item in found),
            "sites": [item.payload(on) for item in found],
        },
    )
