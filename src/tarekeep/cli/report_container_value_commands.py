"""What the pool is worth, yard against street."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.container_value import container_values
from tarekeep.money import format_cents


@reports.command("container-value")
@click.option(
    "--as-of",
    "as_of_text",
    default=None,
    help="The day to value the pool on; today by default.",
)
@csv_option
@click.pass_obj
def container_value_report(
    context: AppContext, as_of_text: str | None, out_path: str | None
) -> None:
    """What each type is worth in deposit, split between out and on site."""
    on = day_or_today(context, as_of_text, field="as-of")
    found = container_values(context.database.connection, on=on)
    rows = [
        (
            item.type_code,
            item.type_name,
            format_cents(item.rate_cents),
            str(item.out_with_parties),
            format_cents(item.out_value_cents),
            str(item.on_site),
            format_cents(item.site_value_cents),
            format_cents(item.total_value_cents),
        )
        for item in found
    ]
    out_value = sum(item.out_value_cents for item in found)
    site_value = sum(item.site_value_cents for item in found)
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("TYPE", "NAME", "RATE", "OUT", "OUT VALUE", "ON SITE", "SITE VALUE", "TOTAL"),
        csv_headers=("type", "name", "rate", "out", "out_value", "on_site", "site_value", "total"),
        closing=(
            f"{format_cents(out_value)} out with customers, {format_cents(site_value)} in the yard"
            if found
            else "the pool holds nothing",
        ),
        payload={
            "as_of": on.isoformat(),
            "types": [item.payload() for item in found],
            "count": len(found),
            "out_value_cents": out_value,
            "site_value_cents": site_value,
            "total_value_cents": out_value + site_value,
        },
    )
