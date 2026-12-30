"""Who keeps their promises and who does not."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.promise_by_party import promises_by_party


@reports.command("promise-parties")
@click.option("--since", "since_text", required=True, help="First pickup day of the period.")
@click.option("--until", "until_text", default=None, help="Last pickup day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def promise_parties_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Each customer's promises over a period, the worst record first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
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
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "PROMISED", "KEPT", "DROPPED", "LAPSED", "KEPT %"), rows))
    lines.append("")
    lines.append(
        f"{len(found)} customer(s) promised {sum(i.promised for i in found)} time(s) "
        f"over {since.isoformat()}..{until.isoformat()}"
        if found
        else f"no promise was made for a pickup between {since.isoformat()} and {until.isoformat()}"
    )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "parties": [item.payload() for item in found],
        "count": len(found),
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "promised", "kept", "dropped", "lapsed", "share_kept"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
