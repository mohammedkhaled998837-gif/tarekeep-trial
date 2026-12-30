"""Labels on a customer, and the list narrowed by one."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.party_commands import parties
from tarekeep.domain.party_lookup import require_party
from tarekeep.domain.party_tags import add_tag, all_tags, remove_tag, tags_for


@parties.command("tag")
@click.argument("reference")
@click.argument("tags", nargs=-1, required=True)
@click.pass_obj
def tag(context: AppContext, reference: str, tags: tuple[str, ...]) -> None:
    """Put one or more labels on a customer."""
    signer = context.signed_in()
    with context.database.transaction() as connection:
        written = [
            add_tag(connection, context.clock, actor=signer, reference=reference, tag=name)
            for name in tags
        ]
    lines = tuple(f"{item.party_code}  {item.tag}" for item in written)
    emit(
        Report(payload={"tags": [item.payload() for item in written]}, lines=lines),
        as_json=context.as_json,
        out=sys.stdout,
    )


@parties.command("untag")
@click.argument("reference")
@click.argument("tags", nargs=-1, required=True)
@click.pass_obj
def untag(context: AppContext, reference: str, tags: tuple[str, ...]) -> None:
    """Take one or more labels off a customer."""
    signer = context.signed_in()
    with context.database.transaction() as connection:
        removed = [
            remove_tag(connection, context.clock, actor=signer, reference=reference, tag=name)
            for name in tags
        ]
    lines = tuple(f"{item.party_code}  {item.tag}  removed" for item in removed)
    emit(
        Report(payload={"removed": [item.payload() for item in removed]}, lines=lines),
        as_json=context.as_json,
        out=sys.stdout,
    )


@parties.command("tags")
@click.argument("reference", required=False)
@click.pass_obj
def tags(context: AppContext, reference: str | None) -> None:
    """The labels on one customer, or every label in use with how many carry it."""
    connection = context.database.connection
    if reference is None:
        found = all_tags(connection)
        rows = [(name, str(count)) for name, count in found]
        lines = list(table(("TAG", "PARTIES"), rows))
        if not rows:
            lines.append("no customer carries a tag yet")
        emit(
            Report(
                payload={"tags": [{"tag": name, "parties": count} for name, count in found]},
                lines=tuple(lines),
            ),
            as_json=context.as_json,
            out=sys.stdout,
        )
        return
    party = require_party(connection, reference)
    on_party = tags_for(connection, party_id=party.id)
    lines = list(table(("TAG", "SINCE"), [(item.tag, item.added_at[:10]) for item in on_party]))
    if not on_party:
        lines.append(f"{party.code} carries no tag")
    emit(
        Report(
            payload={"party": party.code, "tags": [item.payload() for item in on_party]},
            lines=tuple(lines),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )
