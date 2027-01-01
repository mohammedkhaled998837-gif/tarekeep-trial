"""Movement commands: one verb per thing that can happen to a container."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.movement_view import record_movement, show_movement
from tarekeep.clock import parse_iso_date
from tarekeep.domain import movement_reversal, movements, reservation_closing
from tarekeep.domain.reservations import require_reservation
from tarekeep.errors import InputError

Command = TypeVar("Command", bound=Callable[..., Any])


def with_movement_options(command: Command) -> Command:
    """The options every movement shares, declared once."""
    return click.option("--note", "note", default=None, help="Free note.")(
        click.option("--reference", "reference", default=None, help="Docket or order number.")(
            click.option("--on", "on_text", default=None, help="Date the movement happened.")(
                click.option(
                    "--quantity",
                    "quantity",
                    type=int,
                    default=None,
                    help="Count, for a pooled type.",
                )(
                    click.option(
                        "--serial",
                        "serials",
                        multiple=True,
                        help="Container serial; repeat once per container.",
                    )(
                        click.option(
                            "--type",
                            "type_reference",
                            required=True,
                            help="Container type code or id.",
                        )(command)
                    )
                )
            )
        )
    )


@click.group("movements")
def movement_group() -> None:
    """What happened to the pool, one recorded change at a time."""


@movement_group.command("intake")
@with_movement_options
@click.pass_obj
def intake_command(
    context: AppContext,
    *,
    type_reference: str,
    serials: tuple[str, ...],
    quantity: int | None,
    on_text: str | None,
    reference: str | None,
    note: str | None,
) -> None:
    """Take new pooled stock onto the operator's site."""
    signer = context.signed_in()
    if serials:
        raise InputError(
            "serial-tracked stock is added with 'containers register'",
            code="input.serials_on_intake",
        )
    if quantity is None:
        raise InputError("intake needs --quantity", code="input.missing_quantity")
    with context.database.transaction() as connection:
        movement = movements.intake(
            connection,
            context.clock,
            actor=signer,
            type_reference=type_reference,
            occurred_on=day_or_today(context, on_text),
            quantity=quantity,
            reference=reference,
            note=note,
        )
    show_movement(context, movement)


@movement_group.command("issue")
@click.option("--allow-duplicate", is_flag=True, help="A separate movement on the same docket.")
@with_movement_options
@click.option("--party", "party_reference", required=True, help="Party taking the containers.")
@click.option(
    "--reservation",
    "reservation_reference",
    default=None,
    help="The promise this pickup keeps, by id or number.",
)
@click.option(
    "--over-cap",
    "over_cap",
    default=None,
    help="Issue past the party's cap, with the reason written on the movement.",
)
@click.option("--over-promise", help="Issue stock promised to others, with a signed reason.")
@click.pass_obj
def issue_command(
    context: AppContext,
    *,
    type_reference: str,
    party_reference: str,
    serials: tuple[str, ...],
    quantity: int | None,
    on_text: str | None,
    reference: str | None,
    note: str | None,
    allow_duplicate: bool,
    over_promise: str | None,
    reservation_reference: str | None,
    over_cap: str | None,
) -> None:
    """Send containers out and open the deposit they carry."""

    record_movement(
        context,
        movements.issue,
        allow_duplicate=allow_duplicate,
        type_reference=type_reference,
        party_reference=party_reference,
        occurred_on=day_or_today(context, on_text),
        serials=serials,
        quantity=quantity,
        reference=reference,
        note=note,
        over_promise=over_promise,
        reservation_reference=reservation_reference,
        over_cap=over_cap,
    )


@movement_group.command("return")
@click.option("--allow-duplicate", is_flag=True, help="A separate movement on the same docket.")
@with_movement_options
@click.option("--party", "party_reference", required=True, help="Party giving the containers back.")
@click.pass_obj
def return_command(
    context: AppContext,
    *,
    type_reference: str,
    party_reference: str,
    serials: tuple[str, ...],
    quantity: int | None,
    on_text: str | None,
    reference: str | None,
    note: str | None,
    allow_duplicate: bool,
) -> None:
    """Take containers back and release the deposit they carried."""

    record_movement(
        context,
        movements.give_back,
        allow_duplicate=allow_duplicate,
        type_reference=type_reference,
        party_reference=party_reference,
        occurred_on=day_or_today(context, on_text),
        serials=serials,
        quantity=quantity,
        reference=reference,
        note=note,
    )


@movement_group.command("transfer")
@with_movement_options
@click.option("--from", "from_reference", required=True, help="Party holding the containers now.")
@click.option("--to", "to_reference", required=True, help="Party taking custody.")
@click.option(
    "--over-cap",
    "over_cap",
    default=None,
    help="Hand over past the receiver's cap, with the reason written on the movement.",
)
@click.pass_obj
def transfer_command(
    context: AppContext,
    *,
    type_reference: str,
    from_reference: str,
    to_reference: str,
    serials: tuple[str, ...],
    quantity: int | None,
    on_text: str | None,
    reference: str | None,
    note: str | None,
    over_cap: str | None,
) -> None:
    """Move custody between parties, carrying the deposit with it."""

    record_movement(
        context,
        movements.hand_over,
        type_reference=type_reference,
        from_reference=from_reference,
        to_reference=to_reference,
        occurred_on=day_or_today(context, on_text),
        serials=serials,
        quantity=quantity,
        reference=reference,
        note=note,
        over_cap=over_cap,
    )


@movement_group.command("reverse")
@click.argument("movement_id")
@click.option("--reason", required=True, help="Why the original entry was wrong.")
@click.option(
    "--on",
    "on_text",
    default=None,
    help="Defaults to the original day, or today for a loss in a closed period.",
)
@click.pass_obj
def reverse_command(
    context: AppContext, movement_id: str, reason: str, on_text: str | None
) -> None:
    """Record the opposite of a wrongly entered issue, return, transfer or loss."""
    signer = context.signed_in()
    with context.database.transaction() as connection:
        kept = reservation_closing.kept_by(connection, movement_id.strip())
        reversal = movement_reversal.reverse(
            connection,
            context.clock,
            actor=signer,
            movement_id=movement_id,
            reason=reason,
            on=None if on_text is None else parse_iso_date(on_text, field="on"),
        )
        reopened = None if kept is None else require_reservation(connection, kept.id)
    show_movement(context, reversal, reopened)


@movement_group.command("correct-quantity")
@click.argument("movement_id")
@click.option("--quantity", required=True, type=click.IntRange(min=1), help="Correct total issued.")
@click.option("--reason", required=True, help="Why the original quantity was wrong.")
@click.option("--on", "on_text", help="Posting day. Defaults to the issue day or today if closed.")
@click.option("--over-promise", help="Issue stock promised to others, with a signed reason.")
@click.pass_obj
def correct_quantity(
    context: AppContext,
    movement_id: str,
    quantity: int,
    reason: str,
    on_text: str | None,
    over_promise: str | None,
) -> None:
    """Put the quantity of a pooled issue right, at its original deposit and age."""
    record_movement(
        context,
        movement_reversal.correct_quantity,
        over_promise=over_promise,
        movement_id=movement_id,
        quantity=quantity,
        reason=reason,
        on=None if on_text is None else parse_iso_date(on_text, field="on"),
    )
