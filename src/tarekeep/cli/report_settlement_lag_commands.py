"""How long after a statement the money behind it arrives."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.settlement_lag import payment_lags
from tarekeep.money import format_cents


@reports.command("settlement-lag")
@period_options("First day a statement was issued.")
@csv_option
@click.pass_obj
def settlement_lag_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Statements issued in the period, the slowest payment behind them first."""
    since, until = report_period(context, since_text, until_text)
    found = payment_lags(context.database.connection, since=since, until=until)
    rows = [
        (
            item.statement_id,
            item.party_code,
            item.party_name,
            item.issued_on.isoformat(),
            item.paid_on.isoformat() if item.paid_on is not None else "-",
            format_cents(item.closing_cents),
            str(item.days) if item.days is not None else "-",
        )
        for item in found
    ]
    paid = [item for item in found if item.days is not None]
    unpaid = len(found) - len(paid)
    if paid:
        average = sum(item.days or 0 for item in paid) / len(paid)
        summary = (
            f"{len(found)} statement(s), {paid[0].days} day(s) the slowest payment, "
            f"{average:.1f} on average, {unpaid} still unpaid"
        )
    else:
        summary = f"{len(found)} statement(s) issued, none of them paid yet"
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("STATEMENT", "PARTY", "NAME", "ISSUED", "PAID", "CLOSING", "DAYS"),
        csv_headers=(
            "statement",
            "party",
            "name",
            "issued_on",
            "paid_on",
            "closing",
            "days",
        ),
        empty=f"no statement was issued between {since.isoformat()} and {until.isoformat()}",
        closing=(summary,),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "slowest_days": found[0].days if found and found[0].days is not None else None,
            "unpaid": unpaid,
            "statements": [item.payload() for item in found],
        },
    )
