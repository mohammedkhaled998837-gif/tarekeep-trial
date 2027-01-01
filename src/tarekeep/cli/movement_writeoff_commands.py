"""Movements that take containers out of the pool for good or for repair."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.movement_commands import movement_group, with_movement_options
from tarekeep.cli.movement_view import record_movement, show_movement
from tarekeep.domain.movement_writeoffs import quarantine, release, scrap, write_off


@movement_group.command("loss")
@with_movement_options
@click.option("--allow-duplicate", is_flag=True, help="A separate loss on the same docket.")
@click.option("--party", "party_reference", required=True, help="Party that lost the containers.")
@click.pass_obj
def loss_command(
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
    """Record containers as lost; the deposit is forfeited."""
    signer = context.signed_in()
    with context.database.transaction() as connection:
        movement = write_off(
            connection,
            context.clock,
            actor=signer,
            type_reference=type_reference,
            party_reference=party_reference,
            occurred_on=day_or_today(context, on_text),
            serials=serials,
            quantity=quantity,
            reference=reference,
            note=note,
            allow_duplicate=allow_duplicate,
        )
    show_movement(context, movement)


@movement_group.command("damage")
@with_movement_options
@click.option("--party", "party_reference", default=None, help="Party that held the containers.")
@click.pass_obj
def damage_command(
    context: AppContext,
    *,
    type_reference: str,
    party_reference: str | None,
    serials: tuple[str, ...],
    quantity: int | None,
    on_text: str | None,
    reference: str | None,
    note: str | None,
) -> None:
    """Take damaged containers out of service for inspection."""
    record_movement(
        context,
        quarantine,
        type_reference=type_reference,
        serials=serials,
        quantity=quantity,
        occurred_on=day_or_today(context, on_text),
        reference=reference,
        note=note,
        party_reference=party_reference,
    )


@movement_group.command("release")
@with_movement_options
@click.pass_obj
def release_command(
    context: AppContext,
    *,
    type_reference: str,
    serials: tuple[str, ...],
    quantity: int | None,
    on_text: str | None,
    reference: str | None,
    note: str | None,
) -> None:
    """Put inspected containers back into service."""
    record_movement(
        context,
        release,
        type_reference=type_reference,
        serials=serials,
        quantity=quantity,
        occurred_on=day_or_today(context, on_text),
        reference=reference,
        note=note,
    )


@movement_group.command("scrap")
@with_movement_options
@click.pass_obj
def scrap_command(
    context: AppContext,
    *,
    type_reference: str,
    serials: tuple[str, ...],
    quantity: int | None,
    on_text: str | None,
    reference: str | None,
    note: str | None,
) -> None:
    """Destroy inspected containers and take them out of the pool."""
    record_movement(
        context,
        scrap,
        type_reference=type_reference,
        serials=serials,
        quantity=quantity,
        occurred_on=day_or_today(context, on_text),
        reference=reference,
        note=note,
    )
