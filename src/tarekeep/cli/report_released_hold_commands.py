"""Stock that came back into the pool because a promise let go."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.released_holds import released_holds


@reports.command("released-holds")
@click.option("--since", "since_text", required=True, help="First day a hold let go.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def released_hold_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Promises cancelled or lapsed in the period, per customer, the most stock first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = released_holds(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.released),
            str(item.quantity),
            str(item.cancelled),
            str(item.lapsed),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "PROMISES", "STOCK", "CANCELLED", "LAPSED"), rows))
    if not rows:
        lines.append(f"no hold let go between {since.isoformat()} and {until.isoformat()}")
    else:
        lines.append("")
        lines.append(
            f"{len(found)} customer(s) let go of {sum(i.quantity for i in found)} "
            f"container(s) over {since.isoformat()}..{until.isoformat()}"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "quantity": sum(item.quantity for item in found),
        "parties": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "released", "quantity", "cancelled", "lapsed"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
