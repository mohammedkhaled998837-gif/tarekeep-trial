"""How the promises went, month by month."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.promise_months import promise_months


@reports.command("promise-months")
@period_options("First pickup day of the stretch.", "Last pickup day; today by default.")
@csv_option
@click.pass_obj
def promise_months_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Promises by pickup month, with how many were kept and how many lapsed."""
    since, until = report_period(context, since_text, until_text)
    found = promise_months(context.database.connection, since=since, until=until)
    rows = [
        (
            item.month,
            str(item.promised),
            str(item.kept),
            str(item.lapsed),
            str(item.cancelled),
            str(item.still_open),
            f"{item.kept_share:.0%}",
            str(item.by_hand),
        )
        for item in found
    ]
    promised = sum(item.promised for item in found)
    kept = sum(item.kept for item in found)
    closed = sum(item.kept + item.lapsed + item.cancelled for item in found)
    share = 0.0 if closed == 0 else kept / closed
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("MONTH", "PROMISED", "KEPT", "LAPSED", "CANCELLED", "OPEN", "KEPT %", "BY HAND"),
        csv_headers=(
            "month",
            "promised",
            "kept",
            "lapsed",
            "cancelled",
            "still_open",
            "kept_share",
            "by_hand",
        ),
        empty=f"nothing was promised between {since.isoformat()} and {until.isoformat()}",
        closing=(f"{promised} promise(s) over {len(found)} month(s), {share:.0%} kept",),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "points": [item.payload() for item in found],
        },
    )
