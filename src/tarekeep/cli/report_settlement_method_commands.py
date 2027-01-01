"""Deposit money read by the way it arrived."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.settlement_method import settlements_by_method
from tarekeep.money import format_cents


@reports.command("settlement-method")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def settlement_method_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Money taken and paid back in the period, by how it moved, the most first."""
    since, until = report_period(context, since_text, until_text)
    found = settlements_by_method(context.database.connection, since=since, until=until)
    rows = [
        (
            item.method,
            format_cents(item.collected_cents),
            str(item.collected_count),
            format_cents(item.refunded_cents),
            str(item.refunded_count),
            format_cents(item.net_cents),
        )
        for item in found
    ]
    unrecorded = next((item for item in found if item.method == "not recorded"), None)
    total = sum(item.total_cents for item in found)
    closing = [f"{len(found)} method(s), {format_cents(total)} moved"]
    if unrecorded is not None:
        closing.append(f"{format_cents(unrecorded.total_cents)} of it has no method written down")
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("METHOD", "TAKEN", "RECEIPTS", "REFUNDED", "REFUNDS", "NET"),
        csv_headers=(
            "method",
            "collected",
            "collected_count",
            "refunded",
            "refunded_count",
            "net",
        ),
        empty=f"no deposit money moved between {since.isoformat()} and {until.isoformat()}",
        closing=closing,
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "total_cents": total,
            "methods": [item.payload() for item in found],
        },
    )
