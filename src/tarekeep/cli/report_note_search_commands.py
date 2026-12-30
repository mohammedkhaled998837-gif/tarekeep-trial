"""Movements whose note mentions something."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.note_search import notes_matching


@reports.command("notes")
@click.option("--match", "match", required=True, help="The word to look for in the note.")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def notes_report(
    context: AppContext,
    match: str,
    since_text: str,
    until_text: str | None,
    out_path: str | None,
) -> None:
    """Movements whose note holds the word, the newest first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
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
    lines = list(table(("MOVEMENT", "DAY", "KIND", "TYPE", "QTY", "NOTE"), rows))
    if not rows:
        lines.append(
            f"no note between {since.isoformat()} and {until.isoformat()} mentions {match!r}"
        )
    else:
        lines.append("")
        lines.append(f"{len(found)} movement(s) mention {match!r}")
    payload: dict[str, object] = {
        "match": match,
        "since": since.isoformat(),
        "until": until.isoformat(),
        "count": len(found),
        "notes": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("movement", "day", "kind", "type", "quantity", "note"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
