"""Who keeps their promises and who does not."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.promise_by_party import promises_by_party


@reports.command("promise-parties")
@period_options("First pickup day of the period.", "Last pickup day; today by default.")
@csv_option
@click.pass_obj
def promise_parties_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Each customer's promises over a period, the worst record first."""
    since, until = report_period(context, since_text, until_text)
    found = promises_by_party(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.promised),
            str(item.kept),
            str(item.dropped),
            str(item.lapsed),
            f"{item.share_kept * 100:.0f}%",
            str(item.by_hand),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "PROMISED", "KEPT", "DROPPED", "LAPSED", "KEPT %", "BY HAND"),
        csv_headers=(
            "party",
            "name",
            "promised",
            "kept",
            "dropped",
            "lapsed",
            "share_kept",
            "by_hand",
        ),
        closing=(
            f"{len(found)} customer(s) promised {sum(i.promised for i in found)} time(s) "
            f"over {since.isoformat()}..{until.isoformat()}"
            if found
            else f"no promise was made for a pickup between {since} and {until}",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "parties": [item.payload() for item in found],
            "count": len(found),
        },
    )
