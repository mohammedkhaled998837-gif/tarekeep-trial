"""Recording a whole print run of statements in one go."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.statement_commands import statement_group
from tarekeep.domain import statement_delivery
from tarekeep.domain.parties import require_party
from tarekeep.errors import InputError


@statement_group.command("deliver-batch")
@click.option(
    "--method",
    "method",
    required=True,
    help=f"How the run went out: {', '.join(statement_delivery.DELIVERY_METHODS)}.",
)
@click.option("--on", "on_text", default=None, help="Day the run went out; today by default.")
@click.option("--to", "recipient", default=None, help="Who took the run, if not the parties.")
@click.option("--note", default=None, help="Anything worth remembering about the run.")
@click.option("--party", "party_reference", default=None, help="Only one customer's statement.")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=0,
    show_default=True,
    help="Only statements issued at least this many days ago.",
)
@click.pass_obj
def deliver_batch(
    context: AppContext,
    *,
    method: str,
    on_text: str | None,
    recipient: str | None,
    note: str | None,
    party_reference: str | None,
    over_days: int,
) -> None:
    """Record every current statement nobody has handed over as one print run."""
    if over_days < 0:
        raise InputError("over-days cannot be negative", code="input.negative_days")
    signer = context.signed_in()
    delivered_on = day_or_today(context, on_text, field="on")
    with context.database.transaction() as connection:
        only_party = None if party_reference is None else require_party(connection, party_reference)
        written = statement_delivery.record_batch(
            connection,
            context.clock,
            actor=signer,
            method=method,
            delivered_on=delivered_on,
            recipient=recipient,
            note=note,
            party_id=None if only_party is None else only_party.id,
            min_days=over_days,
        )
    rows = [
        (
            item.party_code,
            f"{item.period_start.isoformat()}..{item.period_end.isoformat()}",
            item.method,
            item.delivered_on.isoformat(),
        )
        for item in written
    ]
    lines = list(table(("PARTY", "PERIOD", "HOW", "WHEN"), rows))
    lines.append("")
    lines.append(
        f"recorded {len(written)} statement(s) as handed over"
        if written
        else "there was nothing waiting to be handed over"
    )
    emit(
        Report(
            payload={
                "deliveries": [item.payload() for item in written],
                "count": len(written),
            },
            lines=tuple(lines),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )
