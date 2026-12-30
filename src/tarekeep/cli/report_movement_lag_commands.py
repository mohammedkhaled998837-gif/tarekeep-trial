"""Entries written down days after the day they happened."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.movement_lag import movement_lag


@reports.command("movement-lag")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option(
    "--min-days",
    "min_days",
    type=int,
    default=1,
    show_default=True,
    help="Only the entries written at least this many days after the day they happened.",
)
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def movement_lag_report(
    context: AppContext,
    since_text: str,
    until_text: str | None,
    min_days: int,
    out_path: str | None,
) -> None:
    """Movements written late, the latest entry first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = movement_lag(context.database.connection, since=since, until=until, minimum=min_days)
    rows = [
        (
            item.movement_id,
            item.kind,
            item.type_code,
            item.occurred_on.isoformat(),
            item.recorded_on.isoformat(),
            str(item.days),
            item.actor_name,
        )
        for item in found
    ]
    lines = list(table(("MOVEMENT", "KIND", "TYPE", "HAPPENED", "WRITTEN", "DAYS", "BY"), rows))
    if not rows:
        lines.append(
            f"every entry in {since.isoformat()}..{until.isoformat()} was written the day it "
            "happened"
        )
    else:
        lines.append("")
        lines.append(
            f"{len(found)} late entry(ies), {found[0].days} day(s) the worst, over "
            f"{since.isoformat()}..{until.isoformat()}"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "count": len(found),
        "worst_days": found[0].days if found else 0,
        "entries": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("movement", "kind", "type", "occurred_on", "recorded_on", "days", "actor"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
