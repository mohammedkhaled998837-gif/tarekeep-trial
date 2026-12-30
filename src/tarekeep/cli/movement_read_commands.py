"""Reading the movement journal: one entry, or the entries that match."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.movement_commands import movement_group
from tarekeep.cli.movement_view import party_label
from tarekeep.cli.output import Report, emit, table
from tarekeep.clock import parse_iso_date
from tarekeep.domain import movement_records
from tarekeep.domain.actors import require_actor
from tarekeep.domain.container_types import require_type
from tarekeep.domain.parties import require_party
from tarekeep.errors import InputError
from tarekeep.spec.enums import MovementKind, parse_choice


@movement_group.command("show")
@click.argument("movement_id")
@click.pass_obj
def show_command(context: AppContext, movement_id: str) -> None:
    """Show one movement with the containers, lots and signature behind it."""
    document = movement_records.detail(context.database.connection, movement_id)
    movement = document["movement"]
    lines = [
        f"movement   {movement['id']}  {movement['kind']}  {movement['quantity']} x "
        f"{require_type(context.database.connection, str(movement['type_id'])).code}",
        f"on         {movement['occurred_on']}",
        f"reference  {movement['reference'] or '-'}",
        f"note       {movement['note'] or '-'}",
        f"containers {', '.join(document['container_ids']) or '-'}",
    ]
    for opened in document["holdings_opened"]:
        lines.append(
            f"opened     {opened['id']}  {opened['quantity_issued']} "
            f"at {opened['rate_cents']} cents"
        )
    for consumed in document["holdings_consumed"]:
        lines.append(
            f"consumed   {consumed['holding_id']}  {consumed['quantity']} at "
            f"{consumed['rate_cents']} cents"
        )
    for event in document["audit"]:
        lines.append(f"signed     {event['action']} by {event['actor_id']} at {event['at']}")
    emit(
        Report(payload=document, lines=tuple(lines)),
        as_json=context.as_json,
        out=sys.stdout,
    )


@movement_group.command("list")
@click.option(
    "--party", "party_reference", default=None, help="Only movements that touched a party."
)
@click.option("--type", "type_reference", default=None, help="Only one container type.")
@click.option("--since", "since_text", default=None, help="First day to show.")
@click.option("--until", "until_text", default=None, help="Last day to show.")
@click.option("--actor", "actor_reference", default=None, help="Only one actor's entries.")
@click.option("--kind", "kind_text", default=None, help="Only one kind of movement.")
@click.option("--limit", default=50, show_default=True, help="Maximum rows to print.")
@click.option(
    "--corrected/--no-corrected",
    "corrected",
    default=None,
    help="Only the corrections, or only the entries that were never corrected.",
)
@click.option(
    "--over-cap/--no-over-cap",
    "over_cap",
    default=None,
    help="Only the issues let past a cap, or only the ones that were not.",
)
@click.option("--search", "search", default=None, help="Only notes or references containing this.")
@click.option("--tag", "tag", default=None, help="Only movements to or from a labelled customer.")
@click.option("--out", "out_path", default=None, help="Write the listed rows to this CSV file.")
@click.option("--min-qty", "min_quantity", type=int, default=None, help="Smallest quantity.")
@click.option("--max-qty", "max_quantity", type=int, default=None, help="Largest quantity.")
@click.pass_obj
def list_command(
    context: AppContext,
    *,
    party_reference: str | None,
    type_reference: str | None,
    since_text: str | None,
    until_text: str | None,
    actor_reference: str | None,
    kind_text: str | None,
    limit: int,
    corrected: bool | None,
    over_cap: bool | None,
    min_quantity: int | None,
    max_quantity: int | None,
    search: str | None,
    tag: str | None,
    out_path: str | None,
) -> None:
    """List movements, newest first, optionally for one party, type or period."""
    connection = context.database.connection
    type_id = None if type_reference is None else require_type(connection, type_reference).id
    since = None if since_text is None else parse_iso_date(since_text, field="since")
    until = None if until_text is None else parse_iso_date(until_text, field="until")
    party_id = None if party_reference is None else require_party(connection, party_reference).id
    actor_id = None if actor_reference is None else require_actor(connection, actor_reference).id
    kind = None if kind_text is None else parse_choice(MovementKind, kind_text, field="kind")
    if min_quantity is not None and max_quantity is not None and max_quantity < min_quantity:
        raise InputError(
            "the largest quantity is below the smallest",
            code="input.bad_quantity_range",
            min_quantity=min_quantity,
            max_quantity=max_quantity,
        )
    found = movement_records.recent(
        connection,
        limit=limit,
        type_id=type_id,
        party_id=party_id,
        actor_id=actor_id,
        kind=kind,
        since=since,
        until=until,
        corrections=corrected,
        over_cap=over_cap,
        search=search,
        min_quantity=min_quantity,
        max_quantity=max_quantity,
        tag=tag,
    )
    rows = [
        (
            movement.id,
            movement.occurred_on.isoformat(),
            movement.kind.value,
            str(movement.quantity),
            require_type(connection, movement.type_id).code,
            party_label(connection, movement.from_party_id),
            party_label(connection, movement.to_party_id),
        )
        for movement in found
    ]
    payload: dict[str, object] = {
        "movements": [movement.payload() for movement in found],
        "count": len(found),
    }
    lines = list(table(("ID", "DATE", "KIND", "QTY", "TYPE", "FROM", "TO"), rows))
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("id", "date", "kind", "quantity", "type", "from", "to"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(
        Report(payload=payload, lines=tuple(lines)),
        as_json=context.as_json,
        out=sys.stdout,
    )
