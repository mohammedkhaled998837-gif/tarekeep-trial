"""Actors nobody has heard from."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.actor_quiet import quiet_actors


@reports.command("quiet-actors")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=None,
    help="Only the actors who have recorded nothing for at least this many days.",
)
@click.option("--as-of", "as_of_text", default=None, help="The day to age against; today.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def quiet_actor_report(
    context: AppContext, over_days: int | None, as_of_text: str | None, out_path: str | None
) -> None:
    """Every actor with the last thing they recorded, the silent ones first."""
    on = day_or_today(context, as_of_text, field="as-of")
    found = quiet_actors(context.database.connection, over_days=over_days, on=on)
    rows = [
        (
            item.actor_name,
            item.role,
            "yes" if item.active else "no",
            "-" if item.last_on is None else item.last_on.isoformat(),
            "-" if item.days_since(on) is None else str(item.days_since(on)),
            str(item.records),
        )
        for item in found
    ]
    lines = list(table(("ACTOR", "ROLE", "ACTIVE", "LAST RECORD", "DAYS", "RECORDS"), rows))
    if not rows:
        lines.append("every actor has recorded something recently")
    else:
        silent = [item for item in found if item.records == 0]
        lines.append("")
        lines.append(f"{len(found)} actor(s), {len(silent)} who never recorded anything")
    payload: dict[str, object] = {
        "as_of": on.isoformat(),
        "count": len(found),
        "silent": sum(1 for item in found if item.records == 0),
        "actors": [item.payload(on) for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("actor", "role", "active", "last_record", "days", "records"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
