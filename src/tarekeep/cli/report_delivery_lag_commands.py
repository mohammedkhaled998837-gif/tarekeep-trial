"""How long a statement waits between being written and being handed over."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.delivery_lag import delivery_lags


@reports.command("delivery-lag")
@period_options("First day a statement went out.")
@csv_option
@click.pass_obj
def delivery_lag_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Statements handed over in the period, the longest wait before handover first."""
    since, until = report_period(context, since_text, until_text)
    found = delivery_lags(context.database.connection, since=since, until=until)
    rows = [
        (
            item.statement_id,
            item.party_code,
            item.party_name,
            item.method,
            item.generated_on.isoformat(),
            item.delivered_on.isoformat(),
            str(item.days),
        )
        for item in found
    ]
    average = sum(item.days for item in found) / len(found) if found else 0.0
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("STATEMENT", "PARTY", "NAME", "METHOD", "WRITTEN", "DELIVERED", "DAYS"),
        csv_headers=(
            "statement",
            "party",
            "name",
            "method",
            "generated_on",
            "delivered_on",
            "days",
        ),
        empty=f"no statement went out between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{len(found)} statement(s) went out, {found[0].days} day(s) the longest wait, "
            f"{average:.1f} on average",
        )
        if found
        else (),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "longest_days": found[0].days if found else 0,
            "average_days": average,
            "deliveries": [item.payload() for item in found],
        },
    )
