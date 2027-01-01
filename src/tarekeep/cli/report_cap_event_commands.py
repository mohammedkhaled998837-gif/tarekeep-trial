"""Deposit caps that changed in a period."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.cap_events import cap_events
from tarekeep.money import format_cents


def _cap(cents: int | None) -> str:
    """A cap as the desk says it, with no cap spelled out."""
    return "none" if cents is None else format_cents(cents)


@reports.command("cap-events")
@period_options("First day the cap took effect.")
@csv_option
@click.pass_obj
def cap_event_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Every change to a customer's deposit cap in the period, newest first."""
    since, until = report_period(context, since_text, until_text)
    found = cap_events(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.effective_from.isoformat(),
            _cap(item.was_cents),
            _cap(item.now_cents),
            item.note or "-",
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "FROM", "WAS", "NOW", "WHY"),
        csv_headers=("party", "from", "was", "now", "note"),
        empty=f"no cap changed between {since.isoformat()} and {until.isoformat()}",
        closing=(f"{len(found)} cap change(s) over {since.isoformat()}..{until.isoformat()}",),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "events": [item.payload() for item in found],
        },
    )
