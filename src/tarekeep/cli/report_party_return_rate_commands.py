"""How much of what a customer takes actually comes back."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.party_return_rate import party_return_rates


@reports.command("party-return-rate")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def party_return_rate_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Containers back for every hundred issued, per customer, the weakest rate first."""
    since, until = report_period(context, since_text, until_text)
    found = party_return_rates(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.issued),
            str(item.returned),
            str(item.kept),
            f"{item.rate:.1f}",
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "ISSUED", "RETURNED", "KEPT", "PER 100"),
        csv_headers=("party", "name", "issued", "returned", "kept", "rate"),
        empty=f"nobody was issued stock between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{len(found)} customer(s), {found[0].party_code} the weakest at "
            f"{found[0].rate:.1f} back per hundred issued",
        )
        if found
        else (),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "weakest_rate": found[0].rate if found else 0.0,
            "parties": [item.payload() for item in found],
        },
    )
