"""Who keeps losing the depot's containers."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.loss_by_party import losses_by_party
from tarekeep.money import format_cents


@reports.command("loss-by-party")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def loss_by_party_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Containers that left the pool in the period, by customer, the worst first."""
    since, until = report_period(context, since_text, until_text)
    found = losses_by_party(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.lost),
            str(item.damaged),
            str(item.scrapped),
            str(item.entries),
            str(item.total),
            format_cents(item.value_cents),
        )
        for item in found
    ]
    total = sum(item.total for item in found)
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "LOST", "DAMAGED", "SCRAPPED", "ENTRIES", "TOTAL", "FORFEITED"),
        csv_headers=(
            "party",
            "name",
            "lost",
            "damaged",
            "scrapped",
            "entries",
            "total",
            "forfeited",
        ),
        empty=f"nothing left the pool between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{total} container(s) gone, {format_cents(sum(i.value_cents for i in found))} "
            "forfeited",
        )
        if found
        else (),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "total": total,
            "value_cents": sum(item.value_cents for item in found),
            "parties": [item.payload() for item in found],
        },
    )
