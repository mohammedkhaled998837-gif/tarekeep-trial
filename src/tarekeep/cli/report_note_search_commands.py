"""Movements whose note mentions something."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.note_search import notes_matching


@reports.command("notes")
@click.option("--match", "match", required=True, help="The word to look for in the note.")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def notes_report(
    context: AppContext,
    match: str,
    since_text: str,
    until_text: str | None,
    out_path: str | None,
) -> None:
    """Movements whose note holds the word, the newest first."""
    since, until = report_period(context, since_text, until_text)
    found = notes_matching(context.database.connection, match=match, since=since, until=until)
    rows = [
        (
            item.movement_id,
            item.on.isoformat(),
            item.kind,
            item.type_code,
            str(item.quantity),
            item.note,
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("MOVEMENT", "DAY", "KIND", "TYPE", "QTY", "NOTE"),
        csv_headers=("movement", "day", "kind", "type", "quantity", "note"),
        empty=(f"no note between {since.isoformat()} and {until.isoformat()} mentions {match!r}"),
        closing=(f"{len(found)} movement(s) mention {match!r}",),
        payload={
            "match": match,
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "notes": [item.payload() for item in found],
        },
    )
