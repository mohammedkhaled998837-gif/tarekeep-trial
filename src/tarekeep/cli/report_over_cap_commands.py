"""Customers carrying more deposit than their cap allows right now."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.over_cap import over_cap
from tarekeep.money import format_cents


@reports.command("over-cap")
@click.option("--as-of", "as_of_text", default=None, help="The day to read the cap on; today.")
@csv_option
@click.pass_obj
def over_cap_report(context: AppContext, as_of_text: str | None, out_path: str | None) -> None:
    """Customers past their cap on the day, the furthest past first."""
    on = day_or_today(context, as_of_text, field="as-of")
    found = over_cap(context.database.connection, on=on)
    rows = [
        (
            item.party_code,
            item.party_name,
            format_cents(item.owed_cents),
            format_cents(item.cap_cents),
            format_cents(item.over_cents),
        )
        for item in found
    ]
    total = format_cents(sum(item.over_cents for item in found))
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "OWED", "CAP", "OVER"),
        csv_headers=("party", "name", "owed", "cap", "over"),
        empty=f"no customer is past their cap on {on.isoformat()}",
        closing=(f"{len(found)} customer(s) past a cap, {total} over in total",),
        payload={
            "as_of": on.isoformat(),
            "count": len(found),
            "over_cents": sum(item.over_cents for item in found),
            "parties": [item.payload() for item in found],
        },
    )
