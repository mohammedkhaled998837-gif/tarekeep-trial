"""A delivery of containers registered as one run."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.container_commands import containers
from tarekeep.cli.context import AppContext
from tarekeep.cli.output import Report, emit, table
from tarekeep.clock import parse_iso_date
from tarekeep.domain.container_batches import plan_batch, register_batch


@containers.command("register-batch")
@click.argument("prefix")
@click.option("--type", "type_reference", required=True, help="Container type code or id.")
@click.option("--start", type=int, required=True, help="Number stamped on the first one.")
@click.option("--count", type=int, required=True, help="How many arrived.")
@click.option("--width", type=int, default=None, help="Zero-pad the number to this many digits.")
@click.option("--acquired", "acquired_text", default=None, help="Date the pool acquired them.")
@click.option("--note", default=None, help="What the yard knows about the whole run.")
@click.option("--dry-run", "dry_run", is_flag=True, help="Show the serials without writing them.")
@click.pass_obj
def register_batch_command(
    context: AppContext,
    *,
    prefix: str,
    type_reference: str,
    start: int,
    count: int,
    width: int | None,
    acquired_text: str | None,
    note: str | None,
    dry_run: bool,
) -> None:
    """Add a numbered delivery of containers in one go."""
    signer = context.signed_in()
    acquired_on = (
        context.clock.now().date()
        if acquired_text is None
        else parse_iso_date(acquired_text, field="acquired")
    )
    if dry_run:
        plan = plan_batch(
            context.database.connection,
            type_reference=type_reference,
            prefix=prefix,
            start=start,
            count=count,
            width=width,
        )
        lines = [
            f"would register {len(plan.serials)} {plan.type_code} container(s)",
            f"{plan.serials[0]} .. {plan.serials[-1]}" if plan.serials else "nothing to register",
        ]
        if plan.already_there:
            lines.append(
                f"{len(plan.already_there)} already in the pool, starting {plan.already_there[0]}"
            )
        emit(
            Report(payload=plan.payload(), lines=tuple(lines)),
            as_json=context.as_json,
            out=sys.stdout,
        )
        return
    with context.database.transaction() as connection:
        written = register_batch(
            connection,
            context.clock,
            actor=signer,
            type_reference=type_reference,
            prefix=prefix,
            start=start,
            count=count,
            acquired_on=acquired_on,
            note=note,
            width=width,
        )
    rows = [(item.serial, item.state.value, item.note or "-") for item in written]
    lines = list(table(("SERIAL", "STATE", "NOTE"), rows))
    lines.append("")
    lines.append(f"registered {len(written)} container(s)")
    emit(
        Report(
            payload={
                "containers": [item.payload() for item in written],
                "count": len(written),
            },
            lines=tuple(lines),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )
