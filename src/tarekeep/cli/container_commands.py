"""Container commands."""

from __future__ import annotations

import sys
from datetime import date

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table, yes_no
from tarekeep.clock import parse_iso_date
from tarekeep.domain.containers import (
    history,
    list_containers,
    register,
    require_container,
    set_note,
)
from tarekeep.errors import InputError
from tarekeep.spec.enums import ContainerState, choice_list, parse_choice


@click.group()
def containers() -> None:
    """Individual containers, tracked by serial number."""


@containers.command("register")
@click.argument("serial")
@click.option("--type", "type_reference", required=True, help="Container type code or id.")
@click.option("--acquired", "acquired_text", default=None, help="Date the pool acquired it.")
@click.option("--note", default=None, help="What the yard knows about this one: a dent, a repaint.")
@click.pass_obj
def register_command(
    context: AppContext,
    *,
    serial: str,
    type_reference: str,
    acquired_text: str | None,
    note: str | None,
) -> None:
    """Add one container to the pool, available on site."""
    signer = context.signed_in()
    acquired_on = _day(context, acquired_text)
    with context.database.transaction() as connection:
        container = register(
            connection,
            context.clock,
            actor=signer,
            serial=serial,
            type_reference=type_reference,
            acquired_on=acquired_on,
            note=note,
        )
    emit(
        Report(
            payload={"container": container.payload()},
            lines=(f"{container.id}  {container.serial}  {container.state.value}",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@containers.command("list")
@click.option("--type", "type_reference", default=None, help="Only one container type.")
@click.option(
    "--state", "state_text", default=None, help=f"Only one state: {choice_list(ContainerState)}."
)
@click.option(
    "--holder", "holder_reference", default=None, help="Only containers held by this party."
)
@click.option("--note", "note_search", default=None, help="Only notes containing this.")
@click.option("--tag", "tag", default=None, help="Only containers held by a labelled customer.")
@click.option("--out", "out_path", default=None, help="Write the containers to this CSV file.")
@click.option("--limit", default=200, show_default=True, help="Maximum rows to print.")
@click.pass_obj
def list_command(
    context: AppContext,
    *,
    type_reference: str | None,
    state_text: str | None,
    holder_reference: str | None,
    note_search: str | None,
    tag: str | None,
    out_path: str | None,
    limit: int,
) -> None:
    """List containers by serial."""
    state = None if state_text is None else parse_choice(ContainerState, state_text, field="state")
    found = list_containers(
        context.database.connection,
        type_reference=type_reference,
        state=state,
        holder_reference=holder_reference,
        note_search=note_search,
        tag=tag,
        limit=limit,
    )
    rows = [
        (
            container.serial,
            container.state.value,
            container.holder_party_id or "-",
            container.acquired_on.isoformat(),
            container.note or "-",
        )
        for container in found
    ]
    lines = list(table(("SERIAL", "STATE", "HOLDER", "ACQUIRED", "NOTE"), rows))
    payload: dict[str, object] = {
        "containers": [container.payload() for container in found],
        "count": len(found),
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("serial", "state", "holder", "acquired", "note"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(
        Report(payload=payload, lines=tuple(lines)),
        as_json=context.as_json,
        out=sys.stdout,
    )


@containers.command("note")
@click.argument("reference")
@click.option(
    "--text", "note_text", default=None, help="The note. Pass an empty value to clear it."
)
@click.pass_obj
def note_command(context: AppContext, reference: str, note_text: str | None) -> None:
    """Change what the yard knows about one container."""
    signer = context.signed_in()
    if note_text is None:
        raise InputError(
            "pass --text with the note, or an empty value to clear it", code="input.missing_option"
        )
    with context.database.transaction() as connection:
        container = set_note(
            connection,
            context.clock,
            actor=signer,
            reference=reference,
            note=note_text,
        )
    emit(
        Report(
            payload={"container": container.payload()},
            lines=(f"{container.serial}  note {container.note or '-'}",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@containers.command("show")
@click.argument("reference")
@click.pass_obj
def show(context: AppContext, reference: str) -> None:
    """Show one container by serial or id."""
    container = require_container(context.database.connection, reference)
    lines = (
        f"id         {container.id}",
        f"serial     {container.serial}",
        f"state      {container.state.value}",
        f"holder     {container.holder_party_id or '-'}",
        f"acquired   {container.acquired_on.isoformat()}",
        f"retired    {container.retired_on.isoformat() if container.retired_on else '-'}",
        f"active     {yes_no(container.retired_on is None)}",
        f"note       {container.note or '-'}",
    )
    emit(
        Report(payload={"container": container.payload()}, lines=lines),
        as_json=context.as_json,
        out=sys.stdout,
    )


@containers.command("history")
@click.argument("reference")
@click.pass_obj
def history_command(context: AppContext, reference: str) -> None:
    """Every movement one container took part in, oldest first."""
    connection = context.database.connection
    container = require_container(connection, reference)
    steps = history(connection, container_id=container.id or "")
    payload = {
        "container": container.payload(),
        "steps": [
            {
                "movement_id": step.movement_id,
                "occurred_on": step.occurred_on.isoformat(),
                "kind": step.kind,
                "from_party": step.from_party,
                "to_party": step.to_party,
                "reference": step.reference,
                "actor": step.actor_name,
                "recorded_at": step.recorded_at,
            }
            for step in steps
        ],
        "count": len(steps),
    }
    rows = [
        (
            step.occurred_on.isoformat(),
            step.kind,
            step.from_party or "-",
            step.to_party or "-",
            step.movement_id,
            step.reference or "-",
            step.actor_name,
        )
        for step in steps
    ]
    lines = [f"container   {container.serial}  ({container.state.value})"]
    lines.extend(table(("DATE", "KIND", "FROM", "TO", "MOVEMENT", "REFERENCE", "BY"), rows))
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


def _day(context: AppContext, text: str | None) -> date:
    """The date an operator meant: what they typed, else today."""
    if text is None:
        return context.clock.now().date()
    return parse_iso_date(text, field="date")
