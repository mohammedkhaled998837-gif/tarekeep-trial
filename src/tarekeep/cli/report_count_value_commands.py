"""What the count variances came to in money."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.count_value import count_values
from tarekeep.money import format_cents


@reports.command("count-value")
@period_options("First day a count was posted.")
@csv_option
@click.pass_obj
def count_value_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Posted count variances in the period, valued at the deposit rate, the biggest first."""
    since, until = report_period(context, since_text, until_text)
    found = count_values(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            item.type_code,
            f"{item.variance:+d}",
            format_cents(item.rate_cents),
            format_cents(item.value_cents),
        )
        for item in found
    ]
    short = sum(item.value_cents for item in found if item.value_cents < 0)
    long = sum(item.value_cents for item in found if item.value_cents > 0)
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "TYPE", "VARIANCE", "RATE (YARD AT LIST)", "VALUE"),
        csv_headers=("party", "name", "type", "variance", "rate", "value"),
        empty=(f"no count variance was posted between {since.isoformat()} and {until.isoformat()}"),
        closing=(
            f"{len(found)} line(s), {format_cents(abs(short))} short and {format_cents(long)} long",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "short_cents": short,
            "long_cents": long,
            "lines": [item.payload() for item in found],
        },
    )
