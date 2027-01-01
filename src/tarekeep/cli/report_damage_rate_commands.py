"""How much damage a type takes for every hundred sent out."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.damage_rate import damage_rates


@reports.command("damage-rate")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def damage_rate_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Damage against issues per container type, the worst rate first."""
    since, until = report_period(context, since_text, until_text)
    found = damage_rates(context.database.connection, since=since, until=until)
    rows = [
        (
            item.type_code,
            item.type_name,
            str(item.issued),
            str(item.damaged),
            f"{item.per_hundred:.2f}",
        )
        for item in found
    ]
    issued = sum(item.issued for item in found)
    damaged = sum(item.damaged for item in found)
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("TYPE", "NAME", "ISSUED", "DAMAGED", "PER 100"),
        csv_headers=("type", "name", "issued", "damaged", "per_hundred"),
        empty=f"nothing was issued between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{damaged} damaged of {issued} issued over {since.isoformat()}..{until.isoformat()}",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "issued": issued,
            "damaged": damaged,
            "types": [item.payload() for item in found],
        },
    )
