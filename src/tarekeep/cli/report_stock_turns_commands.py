"""How many times the stock on the shelf went out."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.stock_turns import stock_turns


@reports.command("stock-turns")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def stock_turns_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Issues against the stock standing on site, per type, the most turns first."""
    since, until = report_period(context, since_text, until_text)
    found = stock_turns(context.database.connection, since=since, until=until)
    rows = [
        (item.type_code, item.type_name, str(item.issued), str(item.on_site), f"{item.turns:.2f}")
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("TYPE", "NAME", "ISSUED", "ON SITE", "TURNS"),
        csv_headers=("type", "name", "issued", "on_site", "turns"),
        empty="no container type is on the book",
        closing=(
            f"{sum(item.issued for item in found)} issued over "
            f"{since.isoformat()}..{until.isoformat()}",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "types": [item.payload() for item in found],
        },
    )
