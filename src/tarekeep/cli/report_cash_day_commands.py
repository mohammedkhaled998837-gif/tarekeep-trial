"""The deposit cash, read one day at a time."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import trailing_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import finish_report
from tarekeep.domain.cash_days import cash_days
from tarekeep.domain.parties import require_party
from tarekeep.money import format_cents


@reports.command("daily-cash")
@click.option("--since", "since_text", default=None, help="First day; two weeks back by default.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--party", "party_reference", default=None, help="Only one customer's money.")
@click.option("--out", "out_path", default=None, help="Write the days to this CSV file.")
@click.pass_obj
def daily_cash(
    context: AppContext,
    since_text: str | None,
    until_text: str | None,
    party_reference: str | None,
    out_path: str | None,
) -> None:
    """Deposit money in and out each day, with the balance it left."""
    connection = context.database.connection
    since, until = trailing_period(context, since_text, until_text, days=14)
    only_party = None if party_reference is None else require_party(connection, party_reference)
    walk = cash_days(
        connection,
        since=since,
        until=until,
        party_id=None if only_party is None else only_party.id,
    )
    rows = [
        (
            day.on.isoformat(),
            format_cents(day.collected_cents),
            format_cents(day.refunded_cents),
            format_cents(day.forfeited_cents),
            format_cents(day.correction_cents),
            format_cents(day.net_cents),
            format_cents(day.balance_cents),
            str(day.receipts),
        )
        for day in walk.days
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("DAY", "IN", "OUT", "FORFEITED", "CORRECTIONS", "NET", "BALANCE", "RECEIPTS"),
        csv_headers=("day", "in", "out", "forfeited", "corrections", "net", "balance", "receipts"),
        closing=(
            f"opened at {format_cents(walk.opening_cents)}",
            f"closed at {format_cents(walk.closing_cents)}",
        )
        if walk.days
        else (
            f"no deposit money moved between {since.isoformat()} and {until.isoformat()}; "
            f"the book holds {format_cents(walk.opening_cents)}",
        ),
        payload=walk.payload(),
    )
