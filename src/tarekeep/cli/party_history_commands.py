"""Reading a customer's own history: who changed what, and to what."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.party_commands import parties
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.party_history import history
from tarekeep.domain.party_lookup import require_party
from tarekeep.errors import InputError


@parties.command("history")
@click.argument("reference")
@click.option("--limit", type=int, default=50, show_default=True, help="How many changes.")
@csv_option
@click.pass_obj
def history_command(context: AppContext, reference: str, limit: int, out_path: str | None) -> None:
    """Every change recorded on a customer, newest first."""
    if limit < 1:
        raise InputError("limit must be at least 1", code="input.limit_too_small")
    connection = context.database.connection
    party = require_party(connection, reference)
    found = history(connection, party_id=party.id, limit=limit)
    rows = [(item.at[:16].replace("T", " "), item.actor, item.action, item.what) for item in found]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("WHEN", "WHO", "WHAT", "CHANGE"),
        csv_headers=("when", "who", "what", "change"),
        empty=f"nothing has been changed on {party.code} yet",
        payload={
            "party": party.code,
            "changes": [item.payload() for item in found],
            "count": len(found),
        },
    )
