"""Promises against the stock that can keep them."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.promise_load import promise_loads


@reports.command("promise-load")
@click.option(
    "--short-only", "short_only", is_flag=True, help="Only the types the yard cannot supply."
)
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def promise_load_report(context: AppContext, short_only: bool, out_path: str | None) -> None:
    """Open promises per type against the stock standing on site."""
    found = promise_loads(context.database.connection)
    if short_only:
        found = [item for item in found if item.short_cents]
    rows = [
        (
            item.type_code,
            item.type_name,
            str(item.promised),
            str(item.on_site),
            str(item.out_with_parties),
            str(item.short_cents),
        )
        for item in found
    ]
    lines = list(table(("TYPE", "NAME", "PROMISED", "ON SITE", "OUT", "SHORT"), rows))
    lines.append("")
    short = sum(item.short_cents for item in found)
    lines.append(
        f"{short} promised container(s) the yard cannot supply today"
        if short
        else "every open promise can be kept from what is on site"
    )
    payload: dict[str, object] = {
        "types": [item.payload() for item in found],
        "count": len(found),
        "short": short,
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("type", "name", "promised", "on_site", "out", "short"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
