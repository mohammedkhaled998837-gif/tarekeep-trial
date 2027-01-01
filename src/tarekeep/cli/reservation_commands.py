"""Reservation commands: promises of stock to a customer."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.domain import reservation_capacity, reservation_closing, reservations
from tarekeep.domain.container_types import require_type
from tarekeep.domain.parties import require_party


@click.group("reservations")
def reservation_group() -> None:
    """Promises of pooled stock, and the room left to make another."""


@reservation_group.command("add")
@click.argument("party")
@click.argument("type_code")
@click.option("--quantity", type=int, required=True, help="How many containers are promised.")
@click.option("--pickup", "pickup_on", required=True, help="The day the customer collects.")
@click.option(
    "--hold-until",
    "hold_until",
    default=None,
    help="The last day the promise stands. Default: the pickup day.",
)
@click.option("--note", default=None, help="Why the promise was made.")
@click.pass_obj
def add(
    context: AppContext,
    party: str,
    type_code: str,
    quantity: int,
    pickup_on: str,
    hold_until: str | None,
    note: str | None,
) -> None:
    """Promise a quantity of one type to a party for a pickup day."""
    signer = context.signed_in()
    pickup = day_or_today(context, pickup_on, field="pickup")
    expiry = None if hold_until is None else day_or_today(context, hold_until, field="hold-until")
    with context.database.transaction() as connection:
        promised = reservations.create_reservation(
            connection,
            context.clock,
            actor=signer,
            party_reference=party,
            type_reference=type_code,
            quantity=quantity,
            pickup_on=pickup,
            expires_on=expiry,
            note=note,
        )
        described = reservations.describe(connection, promised, as_of=context.clock.now().date())
        free = reservation_capacity.free_quantity(
            connection, type_id=promised.type_id, as_of=context.clock.now().date()
        )
    emit(
        Report(
            payload={"reservation": described, "free_after": free},
            lines=(
                f"{promised.id}  {described['party_code']}  {described['type_code']}  "
                f"{promised.quantity} promised for {described['pickup_on']}",
                f"free after this promise: {free}",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@reservation_group.command("list")
@click.option("--party", default=None, help="Only one party, by code or id.")
@click.option("--type", "type_code", default=None, help="Only one container type, by code.")
@click.option("--all", "include_closed", is_flag=True, help="Include closed and lapsed promises.")
@click.option("--out", "out_path", default=None, help="Write the rows to a CSV file.")
@click.pass_obj
def list_command(
    context: AppContext,
    party: str | None,
    type_code: str | None,
    include_closed: bool,
    out_path: str | None,
) -> None:
    """Promises that still stand, soonest pickup first."""
    connection = context.database.connection
    party_id = None if party is None else require_party(connection, party).id
    type_id = None if type_code is None else require_type(connection, type_code).id
    as_of = context.clock.now().date()
    found = reservations.list_reservations(
        connection,
        as_of=as_of,
        party_id=party_id,
        type_id=type_id,
        include_closed=include_closed,
    )
    described = [reservations.describe(connection, item, as_of=as_of) for item in found]
    rows = [
        (
            item["id"],
            item["party_code"],
            item["type_code"],
            str(item["quantity"]),
            item["pickup_on"],
            item["expires_on"],
            "fulfilled by hand" if item["by_hand"] else item["status"],
            str(item["days_to_pickup"]),
        )
        for item in described
    ]
    if out_path is not None:
        write_csv(
            out_path,
            headers=(
                "id",
                "party",
                "type",
                "quantity",
                "pickup_on",
                "expires_on",
                "status",
                "days_to_pickup",
            ),
            rows=rows,
        )
    emit(
        Report(
            payload={"reservations": described, "count": len(described)},
            lines=tuple(
                table(
                    ("ID", "PARTY", "TYPE", "QTY", "PICKUP", "HOLD UNTIL", "STATUS", "IN DAYS"),
                    rows,
                )
            )
            or ("no reservations stand",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@reservation_group.command("show")
@click.argument("reference")
@click.pass_obj
def show(context: AppContext, reference: str) -> None:
    """Show one promise by id or number."""
    connection = context.database.connection
    found = reservations.require_reservation(connection, reference)
    as_of = context.clock.now().date()
    described = reservations.describe(connection, found, as_of=as_of)
    lines = [
        f"id         {found.id}",
        f"party      {described['party_code']}",
        f"type       {described['type_code']}",
        f"quantity   {found.quantity}",
        f"pickup     {described['pickup_on']}  ({described['days_to_pickup']} day(s) away)",
        f"hold until {described['expires_on']}",
        f"status     {found.status.value}",
    ]
    if found.note:
        lines.append(f"note       {found.note}")
    if found.closed_at is not None:
        lines.append(f"closed     {described['closed_at']}")
    if found.by_hand:
        lines.append("by hand    nothing issued")
    if found.movement_id:
        lines.append(f"movement   {found.movement_id}")
    if found.close_note:
        lines.append(f"reason     {found.close_note}")
    emit(
        Report(payload={"reservation": described}, lines=tuple(lines)),
        as_json=context.as_json,
        out=sys.stdout,
    )


@reservation_group.command("fulfil")
@click.argument("reference")
@click.option("--note", default=None, help="What was handed over.")
@click.option("--movement", "movement_id", help="The unused issue which kept this promise.")
@click.option("--by-hand", is_flag=True, help="Close without an issue. Give a reason with --note.")
@click.pass_obj
def fulfil(
    context: AppContext, reference: str, note: str | None, movement_id: str | None, by_hand: bool
) -> None:
    """Link a promise to a single matching issue or close it by hand."""
    signer = context.signed_in()
    with context.database.transaction() as connection:
        kept = reservation_closing.fulfil_reservation(
            connection,
            context.clock,
            actor=signer,
            reference=reference,
            note=note,
            movement_id=movement_id,
            by_hand=by_hand,
        )
    emit(
        Report(
            payload={"reservation": kept.payload()},
            lines=(
                f"{kept.id}  fulfilled by hand, nothing was issued"
                if kept.by_hand
                else f"{kept.id}  fulfilled by {kept.movement_id}  {kept.quantity} promised",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@reservation_group.command("cancel")
@click.argument("reference")
@click.option("--reason", default=None, help="Why the promise is dropped.")
@click.pass_obj
def cancel(context: AppContext, reference: str, reason: str | None) -> None:
    """Drop a promise and give its capacity back to the pool."""
    signer = context.signed_in()
    with context.database.transaction() as connection:
        dropped = reservation_closing.cancel_reservation(
            connection, context.clock, actor=signer, reference=reference, reason=reason
        )
    emit(
        Report(
            payload={"reservation": dropped.payload()},
            lines=(f"{dropped.id}  cancelled  {dropped.quantity} container(s) free again",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@reservation_group.command("expire")
@click.pass_obj
def expire(context: AppContext) -> None:
    """Write down every promise whose expiry day has gone by."""
    signer = context.signed_in()
    with context.database.transaction() as connection:
        lapsed = reservation_closing.expire_due(connection, context.clock, actor=signer)
        rows = [
            (
                item.id,
                reservations.party_name(connection, item.party_id),
                str(item.quantity),
                item.expires_on.isoformat(),
            )
            for item in lapsed
        ]
    emit(
        Report(
            payload={"expired": [item.payload() for item in lapsed], "count": len(lapsed)},
            lines=tuple(table(("ID", "PARTY", "QTY", "LAPSED ON"), rows)) or ("nothing to lapse",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@reservation_group.command("capacity")
@click.option("--type", "type_code", default=None, help="Only one container type, by code.")
@click.pass_obj
def capacity(context: AppContext, type_code: str | None) -> None:
    """On-site, promised and free for each container type."""
    connection = context.database.connection
    type_id = None if type_code is None else require_type(connection, type_code).id
    as_of = context.clock.now().date()
    rows = reservation_capacity.capacity(connection, as_of=as_of, type_id=type_id)
    lines = table(
        ("TYPE", "ON SITE", "PROMISED", "FREE"),
        [
            (row["type_code"], str(row["on_site"]), str(row["reserved"]), str(row["free"]))
            for row in rows
        ],
    )
    emit(
        Report(
            payload={"capacity": rows, "count": len(rows)},
            lines=tuple(lines) or ("no container types",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )
