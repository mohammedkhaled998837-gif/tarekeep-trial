"""How much of each type comes back after it goes out."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.type_return_rate import type_return_rates


@reports.command("type-return-rate")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def type_return_rate_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Containers back for every hundred issued, per type, the weakest rate first."""
    since, until = report_period(context, since_text, until_text)
    found = type_return_rates(context.database.connection, since=since, until=until)
    rows = [
        (
            item.type_code,
            item.type_name,
            str(item.issued),
            str(item.returned),
            f"{item.rate:.1f}",
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("TYPE", "NAME", "ISSUED", "RETURNED", "PER 100"),
        csv_headers=("type", "name", "issued", "returned", "rate"),
        empty=f"nothing was issued between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{len(found)} type(s), {found[0].type_code} the weakest at "
            f"{found[0].rate:.1f} back per hundred issued",
        )
        if found
        else (),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "weakest_rate": found[0].rate if found else 0.0,
            "types": [item.payload() for item in found],
        },
    )
