"""How the period's statements reached the customers."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.delivery_methods import deliveries_by_method


@reports.command("delivery-methods")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def delivery_method_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Statements handed over in the period, counted by the way they went out."""
    since, until = report_period(context, since_text, until_text)
    reading = deliveries_by_method(context.database.connection, since=since, until=until)
    rows = [
        (
            method.method,
            str(method.deliveries),
            str(method.parties),
            str(method.statements),
            f"{reading.share(method) * 100:.0f}%",
        )
        for method in reading.methods
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("WAY OUT", "HANDOVERS", "PARTIES", "STATEMENTS", "SHARE"),
        csv_headers=("method", "deliveries", "parties", "statements", "share"),
        empty=(f"no statement was handed over between {since.isoformat()} and {until.isoformat()}"),
        closing=(f"{reading.total} handover(s) over {since.isoformat()}..{until.isoformat()}",),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "total": reading.total,
            "methods": [
                {
                    **method.payload(),
                    "share": round(reading.share(method), 4),
                }
                for method in reading.methods
            ],
        },
    )
