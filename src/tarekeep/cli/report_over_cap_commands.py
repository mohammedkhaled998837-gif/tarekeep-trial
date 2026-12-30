"""Customers carrying more deposit than their cap allows right now."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.over_cap import over_cap
from tarekeep.money import format_cents


@reports.command("over-cap")
@click.option("--as-of", "as_of_text", default=None, help="The day to read the cap on; today.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def over_cap_report(context: AppContext, as_of_text: str | None, out_path: str | None) -> None:
    """Customers past their cap on the day, the furthest past first."""
    on = day_or_today(context, as_of_text, field="as-of")
    found = over_cap(context.database.connection, on=on)
    rows = [
        (
            item.party_code,
            item.party_name,
            format_cents(item.owed_cents),
            format_cents(item.cap_cents),
            format_cents(item.over_cents),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "OWED", "CAP", "OVER"), rows))
    if not rows:
        lines.append(f"no customer is past their cap on {on.isoformat()}")
    else:
        lines.append("")
        total = format_cents(sum(item.over_cents for item in found))
        lines.append(f"{len(found)} customer(s) past a cap, {total} over in total")
    payload: dict[str, object] = {
        "as_of": on.isoformat(),
        "count": len(found),
        "over_cents": sum(item.over_cents for item in found),
        "parties": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "owed", "cap", "over"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
