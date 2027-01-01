"""The agreed prices: what one customer pays per container, and since when."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.party_commands import parties
from tarekeep.cli.report_output import emit_lines
from tarekeep.domain import party_rates
from tarekeep.domain.container_types import require_type
from tarekeep.domain.parties import require_party
from tarekeep.domain.rate_withdrawal import withdraw
from tarekeep.money import format_cents, parse_cents
from tarekeep.spec.models import PartyRate


@parties.command("rate")
@click.argument("reference")
@click.argument("type_code")
@click.option(
    "--deposit", "deposit_text", required=True, help="Agreed deposit per container, e.g. 6.50."
)
@click.option("--from", "from_text", required=True, help="The day the agreement starts.")
@click.option("--note", default=None, help="Why the price was agreed.")
@click.pass_obj
def rate(
    context: AppContext,
    reference: str,
    type_code: str,
    deposit_text: str,
    from_text: str,
    note: str | None,
) -> None:
    """Agree a deposit with one party for one container type."""
    signer = context.signed_in()
    deposit_cents = parse_cents(deposit_text, field="deposit")
    effective_from = day_or_today(context, from_text)
    with context.database.transaction() as connection:
        agreed = party_rates.set_rate(
            connection,
            context.clock,
            actor=signer,
            party_reference=reference,
            type_reference=type_code,
            deposit_cents=deposit_cents,
            effective_from=effective_from,
            note=note,
        )
        party = require_party(connection, agreed.party_id)
        container_type = require_type(connection, agreed.container_type_id)
    emit(
        Report(
            payload={"party_rate": agreed.payload()},
            lines=(
                f"{party.code}  {container_type.code}  {format_cents(agreed.deposit_cents)}"
                f"  from {agreed.effective_from.isoformat()}",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@parties.command("rates")
@click.argument("reference")
@click.option("--type", "type_code", default=None, help="Only one container type, by code.")
@click.option(
    "--current",
    "current_only",
    is_flag=True,
    help="Only the price in force today, one line per type.",
)
@click.pass_obj
def rates(context: AppContext, reference: str, type_code: str | None, current_only: bool) -> None:
    """Every deposit agreed with one party, oldest first."""
    connection = context.database.connection
    party = require_party(connection, reference)
    type_id = None if type_code is None else require_type(connection, type_code).id
    found = party_rates.rates_for(connection, party_id=party.id, type_id=type_id)
    if current_only:
        today = context.clock.now().date()
        latest: dict[str, PartyRate] = {}
        for item in found:
            in_force = party_rates.rate_in_force(
                connection, party_id=party.id, type_id=item.container_type_id, on=today
            )
            if in_force is not None:
                latest[in_force.id] = in_force
        found = sorted(latest.values(), key=lambda item: item.container_type_id)
    rows = [
        (
            require_type(connection, item.container_type_id).code,
            format_cents(item.deposit_cents),
            item.effective_from.isoformat(),
            item.note or "",
        )
        for item in found
    ]
    emit(
        Report(
            payload={
                "party_rates": [item.payload() for item in found],
                "count": len(found),
                "current_only": current_only,
            },
            lines=tuple(table(("TYPE", "DEPOSIT", "FROM", "NOTE"), rows))
            or (f"no agreed rates for {party.code}",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@parties.command("withdraw-rate")
@click.argument("party_reference")
@click.argument("type_code")
@click.option("--from", "from_text", required=True, help="First day of the future price.")
@click.option("--reason", required=True, help="Why this price is being withdrawn.")
@click.pass_obj
def withdraw_rate(
    context: AppContext, party_reference: str, type_code: str, from_text: str, reason: str
) -> None:
    """Withdraw a future agreed deposit price before any lot uses it."""
    start = day_or_today(context, from_text, field="effective date")
    with context.signed_transaction() as (connection, signer):
        rate_id = withdraw(
            connection,
            context.clock,
            actor=signer,
            container_type=require_type(connection, type_code),
            party=require_party(connection, party_reference),
            start=start,
            reason=reason,
        )
    emit_lines(context, {"withdrawn_id": rate_id}, (f"Withdrew {rate_id} scheduled for {start}",))
