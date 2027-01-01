"""Statements issued that nobody can prove were handed over."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.statement_undelivered import undelivered_statements
from tarekeep.money import format_cents


@reports.command("statement-undelivered")
@period_options("First day a statement was issued.")
@csv_option
@click.pass_obj
def statement_undelivered_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Statements issued in the period with no handover recorded, the oldest first."""
    since, until = report_period(context, since_text, until_text)
    found = undelivered_statements(
        context.database.connection, since=since, until=until, today=until
    )
    rows = [
        (
            item.statement_id,
            item.party_code,
            item.party_name,
            item.issued_on.isoformat(),
            format_cents(item.closing_cents),
            str(item.waiting_days),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("STATEMENT", "PARTY", "NAME", "ISSUED", "CLOSING", "DAYS"),
        csv_headers=("statement", "party", "name", "issued_on", "closing", "waiting_days"),
        empty=(
            f"every statement issued between {since.isoformat()} and {until.isoformat()} "
            "has a handover"
        ),
        closing=(
            f"{len(found)} statement(s) with no handover, {found[0].party_code} waiting "
            f"{found[0].waiting_days} day(s)",
        )
        if found
        else (),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "oldest_days": found[0].waiting_days if found else 0,
            "statements": [item.payload() for item in found],
        },
    )
