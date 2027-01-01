"""Claims that a statement is wrong: raising one and deciding it."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.statement_commands import statement_group
from tarekeep.domain import statement_disputes
from tarekeep.domain.parties import require_party
from tarekeep.errors import InputError


@statement_group.command("dispute")
@click.argument("statement_id")
@click.option("--reason", required=True, help="What the customer says is wrong.")
@click.pass_obj
def dispute(context: AppContext, statement_id: str, reason: str) -> None:
    """Record that a customer says this statement is wrong."""
    signer = context.signed_in()
    with context.database.transaction() as connection:
        raised = statement_disputes.raise_dispute(
            connection,
            context.clock,
            actor=signer,
            statement_reference=statement_id,
            reason=reason,
        )
    emit(
        Report(
            payload={"dispute": raised.payload()},
            lines=(f"{raised.id}  open  on {raised.statement_id}  since {raised.raised_on}",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@statement_group.command("disputes")
@click.option(
    "--status",
    default=None,
    help="Only one state: open, upheld or rejected.",
)
@click.option("--party", "party_reference", default=None, help="Only one party, by code or id.")
@click.pass_obj
def disputes(context: AppContext, status: str | None, party_reference: str | None) -> None:
    """Claims that a statement is wrong, newest first."""
    connection = context.database.connection
    if status is not None and status not in {"open", "upheld", "rejected"}:
        raise InputError(
            "status must be open, upheld or rejected",
            code="input.invalid_status",
            field="status",
            value=status,
        )
    party_id = None if party_reference is None else require_party(connection, party_reference).id
    found = statement_disputes.disputes(connection, status=status, party_id=party_id)
    rows = [
        (
            item.id,
            item.statement_id,
            require_party(
                connection, statement_disputes.party_of(connection, item.statement_id)
            ).code,
            item.raised_on.isoformat(),
            item.status,
        )
        for item in found
    ]
    emit(
        Report(
            payload={"disputes": [item.payload() for item in found], "count": len(found)},
            lines=tuple(table(("DISPUTE", "STATEMENT", "PARTY", "RAISED", "STATUS"), rows))
            or ("no disputes",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@statement_group.command("resolve")
@click.argument("dispute_id")
@click.option("--upheld", "upheld", is_flag=True, help="The customer was right.")
@click.option("--rejected", "rejected", is_flag=True, help="The statement stands.")
@click.option("--note", required=True, help="Why the decision went that way.")
@click.pass_obj
def resolve(context: AppContext, dispute_id: str, upheld: bool, rejected: bool, note: str) -> None:
    """Decide a dispute one way or the other."""
    signer = context.signed_in()
    if upheld == rejected:
        raise InputError(
            "pass exactly one of --upheld or --rejected",
            code="input.conflicting_options",
        )
    with context.database.transaction() as connection:
        resolved = statement_disputes.resolve_dispute(
            connection,
            context.clock,
            actor=signer,
            reference=dispute_id,
            upheld=upheld,
            note=note,
        )
        pending = statement_disputes.needing_correction(connection)
    lines = [f"{resolved.id}  {resolved.status}  on {resolved.statement_id}"]
    if upheld:
        still = [item.id for item in pending if item.statement_id == resolved.statement_id]
        if still:
            lines.append(
                "the statement still needs replacing: statements supersede "
                f"{resolved.statement_id} --dispute {resolved.id} --force"
            )
    emit(
        Report(payload={"dispute": resolved.payload()}, lines=tuple(lines)),
        as_json=context.as_json,
        out=sys.stdout,
    )
