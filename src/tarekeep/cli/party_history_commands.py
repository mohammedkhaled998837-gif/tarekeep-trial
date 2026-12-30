"""Reading a customer's own history: who changed what, and to what."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.party_commands import parties
from tarekeep.domain.party_history import history
from tarekeep.domain.party_lookup import require_party
from tarekeep.errors import InputError


@parties.command("history")
@click.argument("reference")
@click.option("--limit", type=int, default=50, show_default=True, help="How many changes.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def history_command(context: AppContext, reference: str, limit: int, out_path: str | None) -> None:
    """Every change recorded on a customer, newest first."""
    if limit < 1:
        raise InputError("limit must be at least 1", code="input.limit_too_small")
    connection = context.database.connection
    party = require_party(connection, reference)
    found = history(connection, party_id=party.id, limit=limit)
    rows = [(item.at[:16].replace("T", " "), item.actor, item.action, item.what) for item in found]
    lines = list(table(("WHEN", "WHO", "WHAT", "CHANGE"), rows))
    if not rows:
        lines.append(f"nothing has been changed on {party.code} yet")
    payload: dict[str, object] = {
        "party": party.code,
        "changes": [item.payload() for item in found],
        "count": len(found),
    }
    if out_path is not None:
        target = write_csv(out_path, headers=("when", "who", "what", "change"), rows=rows)
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
