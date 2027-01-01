"""Agreed deposit rates changed on customers in a period."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.rate_trail import rate_trail
from tarekeep.money import format_cents


def _rate(cents: int | None) -> str:
    """A rate as the desk says it, with no earlier rate spelled out."""
    return "none" if cents is None else format_cents(cents)


@reports.command("rate-trail")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def rate_trail_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Agreed rate changes in the period, the newest first, with what the rate was before."""
    since, until = report_period(context, since_text, until_text)
    found = rate_trail(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.on.isoformat(),
            _rate(item.was_cents),
            _rate(item.now_cents),
            item.actor_name,
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "DAY", "WAS", "NOW", "BY"),
        csv_headers=("party", "day", "was", "now", "actor"),
        empty=f"no rate was agreed between {since.isoformat()} and {until.isoformat()}",
        closing=(f"{len(found)} agreement(s) set or moved",),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "changes": [item.payload() for item in found],
        },
    )
