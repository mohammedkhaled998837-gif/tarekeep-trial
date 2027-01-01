"""Promises against the stock that can keep them."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.promise_load import promise_loads


@reports.command("promise-load")
@click.option(
    "--short-only", "short_only", is_flag=True, help="Only the types the yard cannot supply."
)
@csv_option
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
    short = sum(item.short_cents for item in found)
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("TYPE", "NAME", "PROMISED", "ON SITE", "OUT", "SHORT"),
        csv_headers=("type", "name", "promised", "on_site", "out", "short"),
        closing=(
            f"{short} promised container(s) the yard cannot supply today"
            if short
            else "every open promise can be kept from what is on site",
        ),
        payload={
            "types": [item.payload() for item in found],
            "count": len(found),
            "short": short,
        },
    )
