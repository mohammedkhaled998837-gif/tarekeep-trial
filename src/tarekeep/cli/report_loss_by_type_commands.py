"""What left the pool, by container type."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.loss_by_type import losses_by_type
from tarekeep.money import format_cents


@reports.command("loss-by-type")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def loss_by_type_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Containers that left the pool in the period, by type, the worst first."""
    since, until = report_period(context, since_text, until_text)
    found = losses_by_type(context.database.connection, since=since, until=until)
    rows = [
        (
            item.type_code,
            item.type_name,
            str(item.lost),
            str(item.damaged),
            str(item.scrapped),
            str(item.total),
            format_cents(item.value_cents),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("TYPE", "NAME", "LOST", "DAMAGED", "SCRAPPED", "TOTAL", "FORFEITED"),
        csv_headers=("type", "name", "lost", "damaged", "scrapped", "total", "forfeited"),
        empty=f"nothing left the pool between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{sum(item.total for item in found)} container(s) out of the pool over "
            f"{since.isoformat()}..{until.isoformat()}, "
            f"{format_cents(sum(i.value_cents for i in found))} forfeited",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "total": sum(item.total for item in found),
            "value_cents": sum(item.value_cents for item in found),
            "types": [item.payload() for item in found],
        },
    )
