"""How long after a period ends its statement is issued."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.statement_lag import statement_lag


@reports.command("statement-lag")
@period_options("First day a statement was issued.")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=None,
    help="Only the statements issued at least this many days after the period.",
)
@csv_option
@click.pass_obj
def statement_lag_report(
    context: AppContext,
    since_text: str,
    until_text: str | None,
    over_days: int | None,
    out_path: str | None,
) -> None:
    """Statements issued in the period, the longest wait after the period end first."""
    since, until = report_period(context, since_text, until_text)
    found = statement_lag(context.database.connection, since=since, until=until)
    if over_days is not None:
        found = tuple(item for item in found if item.days >= over_days)
    rows = [
        (
            item.party_code,
            item.period_end.isoformat(),
            item.issued_on.isoformat(),
            str(item.days),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "PERIOD END", "ISSUED", "DAYS"),
        csv_headers=("party", "period_end", "issued_on", "days"),
        empty=f"no statement was issued between {since.isoformat()} and {until.isoformat()}",
        closing=(f"{len(found)} statement(s), {found[0].days} day(s) the longest wait",)
        if found
        else (),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "longest_days": found[0].days if found else None,
            "statements": [item.payload() for item in found],
        },
    )
