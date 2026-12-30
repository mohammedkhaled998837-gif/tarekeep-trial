"""What the pool is worth, yard against street."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.container_value import container_values
from tarekeep.money import format_cents


@reports.command("container-value")
@click.option(
    "--as-of",
    "as_of_text",
    default=None,
    help="The day to value the pool on; today by default.",
)
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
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
    lines = list(
        table(
            ("TYPE", "NAME", "RATE", "OUT", "OUT VALUE", "ON SITE", "SITE VALUE", "TOTAL"),
            rows,
        )
    )
    lines.append("")
    out_value = sum(item.out_value_cents for item in found)
    site_value = sum(item.site_value_cents for item in found)
    lines.append(
        f"{format_cents(out_value)} out with customers, {format_cents(site_value)} in the yard"
        if found
        else "the pool holds nothing"
    )
    payload: dict[str, object] = {
        "as_of": on.isoformat(),
        "types": [item.payload() for item in found],
        "count": len(found),
        "out_value_cents": out_value,
        "site_value_cents": site_value,
        "total_value_cents": out_value + site_value,
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("type", "name", "rate", "out", "out_value", "on_site", "site_value", "total"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
