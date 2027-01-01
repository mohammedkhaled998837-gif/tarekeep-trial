"""What each customer was charged in deposit, month by month."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.months import biggest_fall, month_totals
from tarekeep.domain.parties import require_party
from tarekeep.domain.party_months import party_months
from tarekeep.money import format_cents


@reports.command("party-months")
@period_options("First day of the stretch.")
@click.option("--party", "party_reference", default=None, help="Only one customer.")
@csv_option
@click.pass_obj
def party_months_report(
    context: AppContext,
    since_text: str,
    until_text: str | None,
    party_reference: str | None,
    out_path: str | None,
) -> None:
    """Deposit charged per customer per month, the newest month first."""
    connection = context.database.connection
    since, until = report_period(context, since_text, until_text)
    party_id = None if party_reference is None else require_party(connection, party_reference).id
    found = party_months(connection, since=since, until=until, party_id=party_id)
    rows = [
        (
            item.month,
            item.party_code,
            item.party_name,
            str(item.issues),
            str(item.quantity),
            format_cents(item.value_cents),
            format_cents(item.collected_cents),
            format_cents(item.unpaid_cents),
        )
        for item in found
    ]
    totals = month_totals((row.month, row.value_cents) for row in found)
    lines = [f"{month}  {format_cents(cents)} charged" for month, cents in totals]
    if found:
        owing = max(found, key=lambda row: row.unpaid_cents)
        if owing.unpaid_cents > 0:
            lines.append(
                f"biggest tab: {owing.party_code} ({owing.party_name}) owes "
                f"{format_cents(owing.unpaid_cents)} for {owing.month}"
            )
        fall = biggest_fall((row.month, row.party_code, row.value_cents) for row in found)
        if fall is not None:
            code, now_cents, before_cents = fall
            name = next(row.party_name for row in found if row.party_code == code)
            lines.append(
                f"biggest fall: {code} ({name}) from {format_cents(before_cents)} "
                f"to {format_cents(now_cents)}"
            )
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=(
            "MONTH",
            "PARTY",
            "NAME",
            "ISSUES",
            "CONTAINERS",
            "CHARGED",
            "COLLECTED",
            "UNPAID",
        ),
        csv_headers=(
            "month",
            "party",
            "name",
            "issues",
            "containers",
            "charged",
            "collected",
            "unpaid",
        ),
        empty=f"nothing was issued between {since.isoformat()} and {until.isoformat()}",
        closing=lines,
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "charged_cents": sum(item.value_cents for item in found),
            "months": [{"month": month, "charged_cents": cents} for month, cents in totals],
            "rows": [item.payload() for item in found],
        },
    )
