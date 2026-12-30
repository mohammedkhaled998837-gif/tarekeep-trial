"""Container type commands, including the deposit price history."""

from __future__ import annotations

import sys
from datetime import date

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table, yes_no
from tarekeep.clock import parse_iso_date
from tarekeep.domain.container_types import (
    change_rate,
    create_type,
    list_types,
    rename_type,
    require_type,
    retire_type,
    set_type_note,
)
from tarekeep.domain.deposit_rates import rates_for
from tarekeep.money import format_cents, parse_cents
from tarekeep.spec.enums import Tracking, choice_list, parse_choice


@click.group()
def types() -> None:
    """Kinds of container and what their deposit is worth."""


@types.command("add")
@click.argument("code")
@click.argument("name")
@click.option(
    "--tracking", default="serial", show_default=True, help=f"One of: {choice_list(Tracking)}."
)
@click.option("--deposit", "deposit_text", required=True, help="Opening deposit, e.g. 30.00.")
@click.option("--from", "from_text", default=None, help="Date the opening rate applies from.")
@click.pass_obj
def add(
    context: AppContext,
    *,
    code: str,
    name: str,
    tracking: str,
    deposit_text: str,
    from_text: str | None,
) -> None:
    """Register a container type with its opening deposit."""
    signer = context.signed_in()
    deposit_cents = parse_cents(deposit_text, field="deposit")
    effective_from = _effective_date(context, from_text)
    with context.database.transaction() as connection:
        container_type = create_type(
            connection,
            context.clock,
            actor=signer,
            code=code,
            name=name,
            tracking=parse_choice(Tracking, tracking, field="tracking"),
            deposit_cents=deposit_cents,
            effective_from=effective_from,
        )
    lines = (
        f"{container_type.id}  {container_type.code}  {container_type.name}"
        f"  deposit {format_cents(deposit_cents)} from {effective_from.isoformat()}",
    )
    emit(
        Report(payload={"type": container_type.payload()}, lines=lines),
        as_json=context.as_json,
        out=sys.stdout,
    )


@types.command("list")
@click.option("--all", "include_inactive", is_flag=True, help="Include retired types.")
@click.pass_obj
def list_command(context: AppContext, include_inactive: bool) -> None:
    """List container types by code."""
    found = list_types(context.database.connection, include_inactive=include_inactive)
    rows = []
    for container_type in found:
        history = rates_for(context.database.connection, container_type.id)
        current = format_cents(history[-1].deposit_cents) if history else "-"
        rows.append(
            (
                container_type.code,
                container_type.name,
                container_type.tracking.value,
                current,
                yes_no(container_type.active),
            )
        )
    emit(
        Report(
            payload={"types": [item.payload() for item in found], "count": len(found)},
            lines=tuple(table(("CODE", "NAME", "TRACKING", "DEPOSIT", "ACTIVE"), rows)),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@types.command("show")
@click.argument("reference")
@click.pass_obj
def show(context: AppContext, reference: str) -> None:
    """Show one container type."""
    container_type = require_type(context.database.connection, reference)
    lines = (
        f"id         {container_type.id}",
        f"code       {container_type.code}",
        f"name       {container_type.name}",
        f"tracking   {container_type.tracking.value}",
        f"active     {yes_no(container_type.active)}",
        f"note       {container_type.note or '-'}",
    )
    emit(
        Report(payload={"type": container_type.payload()}, lines=lines),
        as_json=context.as_json,
        out=sys.stdout,
    )


@types.command("note")
@click.argument("reference")
@click.argument("note")
@click.pass_obj
def note(context: AppContext, reference: str, note: str) -> None:
    """Write the note on a type, or clear it with an empty value."""
    signer = context.signed_in()
    with context.database.transaction() as connection:
        container_type = set_type_note(
            connection, context.clock, actor=signer, reference=reference, note=note
        )
    emit(
        Report(
            payload={"type": container_type.payload()},
            lines=(f"{container_type.code}  {container_type.note or '(no note)'}",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@types.command("rate")
@click.argument("reference")
@click.option("--deposit", "deposit_text", required=True, help="New deposit, e.g. 35.00.")
@click.option("--from", "from_text", default=None, help="Date the new rate applies from.")
@click.option("--note", "note", default=None, help="Why the price moved, for the history.")
@click.pass_obj
def rate(
    context: AppContext,
    reference: str,
    deposit_text: str,
    from_text: str | None,
    note: str | None,
) -> None:
    """Announce a new deposit rate from a date."""
    signer = context.signed_in()
    deposit_cents = parse_cents(deposit_text, field="deposit")
    effective_from = _effective_date(context, from_text)
    with context.database.transaction() as connection:
        recorded = change_rate(
            connection,
            context.clock,
            actor=signer,
            reference=reference,
            deposit_cents=deposit_cents,
            effective_from=effective_from,
            note=note,
        )
    lines = (
        f"{recorded.id}  deposit {format_cents(recorded.deposit_cents)}"
        f" from {recorded.effective_from.isoformat()}",
    )
    emit(
        Report(payload={"rate": recorded.payload()}, lines=lines),
        as_json=context.as_json,
        out=sys.stdout,
    )


@types.command("rates")
@click.argument("reference")
@click.option("--out", "out_path", default=None, help="Write the history to this CSV file.")
@click.pass_obj
def rates(context: AppContext, reference: str, out_path: str | None) -> None:
    """Show a type's whole deposit history."""
    container_type = require_type(context.database.connection, reference)
    history = rates_for(context.database.connection, container_type.id)
    rows = [
        (
            item.effective_from.isoformat(),
            format_cents(item.deposit_cents),
            item.note or "-",
        )
        for item in history
    ]
    payload: dict[str, object] = {
        "type": container_type.payload(),
        "rates": [item.payload() for item in history],
    }
    lines = list(table(("EFFECTIVE FROM", "DEPOSIT", "WHY"), rows))
    if out_path is not None:
        target = write_csv(out_path, headers=("effective_from", "deposit", "why"), rows=rows)
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


@types.command("rename")
@click.argument("reference")
@click.argument("name")
@click.pass_obj
def rename(context: AppContext, reference: str, name: str) -> None:
    """Change a type's display name."""
    signer = context.signed_in()
    with context.database.transaction() as connection:
        container_type = rename_type(
            connection, context.clock, actor=signer, reference=reference, name=name
        )
    emit(
        Report(
            payload={"type": container_type.payload()},
            lines=(f"{container_type.code}  {container_type.name}",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@types.command("retire")
@click.argument("reference")
@click.pass_obj
def retire(context: AppContext, reference: str) -> None:
    """Stop issuing a type that has nothing left in circulation."""
    _switch(context, reference, active=False)


@types.command("restore")
@click.argument("reference")
@click.pass_obj
def restore(context: AppContext, reference: str) -> None:
    """Put a retired type back into service."""
    _switch(context, reference, active=True)


def _switch(context: AppContext, reference: str, *, active: bool) -> None:
    signer = context.signed_in()
    with context.database.transaction() as connection:
        container_type = retire_type(
            connection, context.clock, actor=signer, reference=reference, active=active
        )
    state = "in service" if container_type.active else "retired"
    emit(
        Report(
            payload={"type": container_type.payload()},
            lines=(f"{container_type.code}  {state}",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


def _effective_date(context: AppContext, text: str | None) -> date:
    """The date a rate starts: what the operator typed, else today."""
    if text is None:
        return context.clock.now().date()
    return parse_iso_date(text, field="effective date")
