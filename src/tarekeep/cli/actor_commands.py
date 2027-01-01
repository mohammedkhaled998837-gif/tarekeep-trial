"""Actor commands."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.output import table, yes_no
from tarekeep.cli.report_output import emit_lines
from tarekeep.domain.actors import (
    create_actor,
    list_actors,
    rename_actor,
    require_actor,
    set_active,
)
from tarekeep.spec.enums import ActorRole, choice_list, parse_choice


@click.group()
def actors() -> None:
    """People and processes that sign changes."""


@actors.command("add")
@click.argument("name")
@click.option(
    "--role", default="operator", show_default=True, help=f"One of: {choice_list(ActorRole)}."
)
@click.pass_obj
def add(context: AppContext, name: str, role: str) -> None:
    """Add an actor. The first one needs no --actor to sign it."""
    signer = context.actor(required=False)
    parsed_role = parse_choice(ActorRole, role, field="role")
    with context.database.transaction() as connection:
        created = create_actor(
            connection, context.clock, name=name, role=parsed_role, created_by=signer
        )
    emit_lines(
        context,
        payload={"actor": created.payload()},
        lines=(f"{created.id}  {created.name}  ({created.role.value})",),
    )


@actors.command("list")
@click.option("--all", "include_inactive", is_flag=True, help="Include deactivated actors.")
@click.pass_obj
def list_command(context: AppContext, include_inactive: bool) -> None:
    """List actors."""
    found = list_actors(context.database.connection, include_inactive=include_inactive)
    rows = [(actor.id, actor.name, actor.role.value, yes_no(actor.active)) for actor in found]
    emit_lines(
        context,
        payload={"actors": [actor.payload() for actor in found], "count": len(found)},
        lines=table(("ID", "NAME", "ROLE", "ACTIVE"), rows),
    )


@actors.command("show")
@click.argument("reference")
@click.pass_obj
def show(context: AppContext, reference: str) -> None:
    """Show one actor by name or id."""
    actor = require_actor(context.database.connection, reference)
    lines = (
        f"id       {actor.id}",
        f"name     {actor.name}",
        f"role     {actor.role.value}",
        f"active   {yes_no(actor.active)}",
    )
    emit_lines(context, {"actor": actor.payload()}, lines)


@actors.command("rename")
@click.argument("reference")
@click.argument("name")
@click.pass_obj
def rename(context: AppContext, reference: str, name: str) -> None:
    """Rename an actor; the id and its signature history stay."""
    with context.signed_transaction() as (connection, signer):
        renamed = rename_actor(
            connection, context.clock, actor=signer, reference=reference, name=name
        )
    emit_lines(context, {"actor": renamed.payload()}, (f"{renamed.id}  {renamed.name}",))


@actors.command("activate")
@click.argument("reference")
@click.pass_obj
def activate(context: AppContext, reference: str) -> None:
    """Let a deactivated actor sign changes again."""
    _switch(context, reference, active=True)


@actors.command("deactivate")
@click.argument("reference")
@click.pass_obj
def deactivate(context: AppContext, reference: str) -> None:
    """Stop an actor signing changes. Nobody may deactivate themselves."""
    _switch(context, reference, active=False)


def _switch(context: AppContext, reference: str, *, active: bool) -> None:
    with context.signed_transaction() as (connection, signer):
        updated = set_active(
            connection, context.clock, actor=signer, reference=reference, active=active
        )
    state = "active" if updated.active else "inactive"
    emit_lines(context, {"actor": updated.payload()}, (f"{updated.id}  {updated.name}  {state}",))
