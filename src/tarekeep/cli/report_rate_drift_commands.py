"""Where a customer's agreed deposit has drifted from the published one."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.rate_drift import rate_drift
from tarekeep.money import format_cents


@reports.command("rate-drift")
@click.option("--as-of", "as_of_text", default=None, help="The day to read rates on; today.")
@click.option(
    "--matching",
    "include_matching",
    is_flag=True,
    help="Also show the agreements that are exactly the published price.",
)
@csv_option
@click.pass_obj
def rate_drift_report(
    context: AppContext,
    as_of_text: str | None,
    include_matching: bool,
    out_path: str | None,
) -> None:
    """Agreed party rates that differ from the published deposit, widest gap first."""
    on = day_or_today(context, as_of_text, field="as-of")
    found = rate_drift(context.database.connection, on=on, include_matching=include_matching)
    rows = [
        (
            item.party_code,
            item.type_code,
            format_cents(item.agreed_cents),
            format_cents(item.published_cents),
            f"{item.difference_cents / 100:+.2f}",
            item.since.isoformat(),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "TYPE", "AGREED", "PUBLISHED", "GAP", "SINCE"),
        csv_headers=("party", "type", "agreed", "published", "gap", "since"),
        empty=f"every agreed rate was the published price on {on.isoformat()}",
        closing=(f"{len(found)} agreement(s) away from the list on {on.isoformat()}",),
        payload={
            "as_of": on.isoformat(),
            "count": len(found),
            "drift": [item.payload() for item in found],
        },
    )
