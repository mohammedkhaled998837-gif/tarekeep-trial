"""Which customers are holding the serial-tracked containers."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.serial_holders import serial_holders
from tarekeep.money import format_cents


@reports.command("serial-holders")
@csv_option
@click.pass_obj
def serial_holder_report(context: AppContext, out_path: str | None) -> None:
    """Serials out with customers, by customer and type, the most first."""
    found = serial_holders(context.database.connection)
    rows = [
        (
            item.party_code,
            item.party_name,
            item.type_code,
            str(item.serials),
            format_cents(item.value_cents),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "TYPE", "SERIALS", "VALUE"),
        csv_headers=("party", "name", "type", "serials", "value"),
        empty="no serial-tracked container is out with a customer",
        closing=(
            f"{sum(i.serials for i in found)} serial(s) out across {len(found)} line(s), "
            f"{format_cents(sum(i.value_cents for i in found))} of deposit",
        ),
        payload={
            "serials": sum(item.serials for item in found),
            "value_cents": sum(item.value_cents for item in found),
            "holders": [item.payload() for item in found],
        },
    )
