"""What the promises nobody collected were worth holding."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.no_show_cost import no_show_costs
from tarekeep.money import format_cents


@reports.command("no-show-cost")
@period_options("First day a promise lapsed.")
@csv_option
@click.pass_obj
def no_show_cost_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Lapsed promises per type with what they held, the most stock first."""
    since, until = report_period(context, since_text, until_text)
    found = no_show_costs(context.database.connection, since=since, until=until)
    rows = [
        (
            item.type_code,
            item.type_name,
            str(item.lapsed),
            str(item.quantity),
            format_cents(item.value_cents),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("TYPE", "NAME", "LAPSED", "HELD", "VALUE"),
        csv_headers=("type", "name", "lapsed", "held", "value"),
        empty=f"no promise lapsed between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{sum(i.lapsed for i in found)} lapsed promise(s) held "
            f"{sum(i.quantity for i in found)} container(s), "
            f"{format_cents(sum(i.value_cents for i in found))} of deposit",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "quantity": sum(item.quantity for item in found),
            "value_cents": sum(item.value_cents for item in found),
            "types": [item.payload() for item in found],
        },
    )
