"""Reissuing a statement: the correction that replaces one that no longer holds."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.output import Report, emit
from tarekeep.cli.statement_commands import _show, statement_group
from tarekeep.domain import statement_disputes, statements
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@statement_group.command("supersede")
@click.argument("statement_id")
@click.option("--reason", default=None, help="Why the statement is being replaced.")
@click.option(
    "--dispute",
    "dispute_reference",
    default=None,
    help="The upheld dispute this correction answers; its reason is used.",
)
@click.option(
    "--force",
    is_flag=True,
    help="Replace a statement that still describes its period.",
)
@click.option(
    "--preview",
    is_flag=True,
    help="Show the corrected figures without reissuing the statement.",
)
@click.pass_obj
def supersede(
    context: AppContext,
    statement_id: str,
    reason: str | None,
    dispute_reference: str | None,
    force: bool,
    preview: bool,
) -> None:
    """Replace an issued statement with a corrected one for the same period."""
    signer = context.signed_in()
    if reason is None and dispute_reference is None:
        raise InputError(
            "pass --reason, or --dispute to answer an upheld claim",
            code="input.missing_option",
        )
    if reason is not None and dispute_reference is not None:
        raise InputError(
            "pass either --reason or --dispute, not both",
            code="input.conflicting_options",
        )
    if preview:
        corrected = statements.preview_supersede(
            context.database.connection,
            statement_id=statement_id,
            require_stale=not force,
        )
        emit(
            Report(
                payload={"preview": corrected.payload()},
                lines=(
                    f"would reissue {statement_id} for {corrected.period_start.isoformat()}"
                    f" to {corrected.period_end.isoformat()}",
                    f"closing  {format_cents(corrected.closing_value_cents)}"
                    f" over {len(corrected.lines)} line(s)",
                ),
            ),
            as_json=context.as_json,
            out=sys.stdout,
        )
        return
    with context.database.transaction() as connection:
        if dispute_reference is None:
            statement = statements.supersede(
                connection,
                context.clock,
                actor=signer,
                statement_id=statement_id,
                reason=reason or "",
                require_stale=not force,
            )
        else:
            dispute = statement_disputes.require_upholdable(
                connection, dispute_reference=dispute_reference, statement_id=statement_id
            )
            statement = statements.supersede(
                connection,
                context.clock,
                actor=signer,
                statement_id=statement_id,
                reason=statement_disputes.reason_for_correction(connection, dispute),
                require_stale=not force,
            )
            if statement.id is None:  # pragma: no cover - a stored statement has one
                raise InputError(
                    "the corrected statement was not stored", code="statement.not_stored"
                )
            statement_disputes.mark_corrected(
                connection,
                context.clock,
                actor=signer,
                dispute=dispute,
                statement_id=statement.id,
            )
    _show(context, statement)
