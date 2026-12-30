"""The deposit cap on a party: set it, and read what it has been."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.party_commands import parties
from tarekeep.clock import parse_iso_date
from tarekeep.domain.parties import require_party, set_deposit_limit
from tarekeep.domain.party_limits import limit_history
from tarekeep.errors import InputError
from tarekeep.money import format_cents, parse_cents


@parties.command("limits")
@click.argument("reference")
@click.option("--out", "out_path", default=None, help="Write the history to this CSV file.")
@click.pass_obj
def limits(context: AppContext, reference: str, out_path: str | None) -> None:
    """Every deposit cap a party has had, oldest first."""
    connection = context.database.connection
    party = require_party(connection, reference)
    history = limit_history(connection, party_id=party.id)
    rows = [
        (on.isoformat(), "-" if limit is None else format_cents(limit), note or "-")
        for on, limit, note in history
    ]
    lines = list(table(("FROM", "CAP", "WHY"), rows))
    if not rows:
        lines.append(f"{party.code} has never had a deposit cap")
    payload: dict[str, object] = {
        "party": party.code,
        "limits": [
            {
                "effective_from": on.isoformat(),
                "limit_cents": limit,
                "limit": "-" if limit is None else format_cents(limit),
                "note": note,
            }
            for on, limit, note in history
        ],
    }
    if out_path is not None:
        target = write_csv(out_path, headers=("from", "cap", "why"), rows=rows)
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


@parties.command("limit")
@click.argument("reference")
@click.option(
    "--deposit-limit", "limit_text", default=None, help="Cap on deposit liability, e.g. 500.00."
)
@click.option("--clear", "clear_limit", is_flag=True, help="Remove the cap.")
@click.option(
    "--from",
    "from_text",
    default=None,
    help="Day the cap applies from; today by default. A past day is refused.",
)
@click.option("--note", "note", default=None, help="Why the cap changed, for the history.")
@click.pass_obj
def limit(
    context: AppContext,
    reference: str,
    limit_text: str | None,
    clear_limit: bool,
    from_text: str | None,
    note: str | None,
) -> None:
    """Cap how much deposit a party may carry, or lift the cap."""
    signer = context.signed_in()
    if clear_limit and limit_text is not None:
        raise InputError(
            "choose either --deposit-limit or --clear",
            code="input.conflicting_options",
        )
    if not clear_limit and limit_text is None:
        raise InputError("pass --deposit-limit or --clear", code="input.missing_option")
    limit_cents = None if clear_limit else parse_cents(limit_text or "", field="deposit limit")
    effective_from = None if from_text is None else parse_iso_date(from_text, field="from")
    with context.database.transaction() as connection:
        party = set_deposit_limit(
            connection,
            context.clock,
            actor=signer,
            reference=reference,
            limit_cents=limit_cents,
            effective_from=effective_from,
            note=note,
        )
    shown = "-" if party.deposit_limit_cents is None else format_cents(party.deposit_limit_cents)
    emit(
        Report(
            payload={"party": party.payload()},
            lines=(f"{party.code}  deposit limit {shown}",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )
