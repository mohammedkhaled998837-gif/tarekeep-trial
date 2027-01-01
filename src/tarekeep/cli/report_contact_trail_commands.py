"""Contact details changed on customers in a period."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.contact_trail import contact_trail


@reports.command("contact-trail")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def contact_trail_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Contact edits in the period, the newest first, with which details moved."""
    since, until = report_period(context, since_text, until_text)
    found = contact_trail(context.database.connection, since=since, until=until)
    rows = [
        (item.party_code, item.on.isoformat(), ", ".join(item.changed), item.actor_name)
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "DAY", "CHANGED", "BY"),
        csv_headers=("party", "day", "changed", "actor"),
        empty=(f"no contact detail changed between {since.isoformat()} and {until.isoformat()}"),
        closing=(f"{len(found)} contact edit(s) over {since.isoformat()}..{until.isoformat()}",),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "changes": [item.payload() for item in found],
        },
    )
