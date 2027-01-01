"""Cycle-count commands."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_input import read_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.clock import parse_iso_date
from tarekeep.domain import count_posting, counts, imports
from tarekeep.domain.container_types import require_type
from tarekeep.domain.parties import find_party
from tarekeep.errors import PartialAnswer


@click.group("counts")
def count_group() -> None:
    """Physical counts of pooled stock, and the variances they turn up."""


@count_group.command("open")
@click.option(
    "--at-party", "party_reference", default=None, help="Party's site; omit for your own."
)
@click.option("--type", "type_references", multiple=True, required=True, help="Type to count.")
@click.pass_obj
def open_command(
    context: AppContext, party_reference: str | None, type_references: tuple[str, ...]
) -> None:
    """Start a count and snapshot what the ledger expects to find."""
    signer = context.signed_in()
    with context.database.transaction() as connection:
        session = counts.open_session(
            connection,
            context.clock,
            actor=signer,
            location_reference=party_reference,
            type_references=type_references,
        )
    _show(context, session)


@count_group.command("import")
@click.argument("session_id")
@click.argument("path")
@click.pass_obj
def import_command(context: AppContext, session_id: str, path: str) -> None:
    """Fill a count session from a CSV of type and counted quantity."""
    signer = context.signed_in()
    rows, headers = read_csv(path)
    imports.require_columns(headers, imports.COUNT_COLUMNS, kind="count")
    with context.database.transaction() as connection:
        outcome = imports.count_rows(connection, actor=signer, session_id=session_id, rows=rows)
    lines = [
        f"rows     {outcome.rows}",
        f"recorded {outcome.created}",
        f"failed   {outcome.failed}",
    ]
    lines.extend(f"line {error.line}: {error.code}: {error.message}" for error in outcome.errors)
    emit(
        Report(payload={"import": outcome.payload()}, lines=tuple(lines)),
        as_json=context.as_json,
        out=sys.stdout,
    )
    if outcome.failed:
        raise PartialAnswer(f"{outcome.failed} of {outcome.rows} rows were refused")


@count_group.command("record")
@click.argument("session_id")
@click.option("--type", "type_reference", required=True, help="Type counted.")
@click.option("--counted", type=int, required=True, help="What was actually found.")
@click.pass_obj
def record_command(context: AppContext, session_id: str, type_reference: str, counted: int) -> None:
    """Record the quantity found for one type."""
    signer = context.signed_in()
    with context.database.transaction() as connection:
        session = counts.record(
            connection,
            actor=signer,
            session_id=session_id,
            type_reference=type_reference,
            counted=counted,
        )
    _show(context, session)


@count_group.command("close")
@click.argument("session_id")
@click.pass_obj
def close_command(context: AppContext, session_id: str) -> None:
    """Freeze the variances once every line has been counted."""
    signer = context.signed_in()
    with context.database.transaction() as connection:
        session = counts.close_session(
            connection, context.clock, actor=signer, session_id=session_id
        )
    _show(context, session)


@count_group.command("cancel")
@click.argument("session_id")
@click.option("--reason", required=True, help="Why the frozen count cannot be posted.")
@click.pass_obj
def cancel(context: AppContext, session_id: str, reason: str) -> None:
    """Cancel a closed count without posting it. A second signer is required."""
    with context.signed_transaction() as (connection, signer):
        session = count_posting.cancel(
            connection, context.clock, actor=signer, session_id=session_id, reason=reason
        )
    _show(context, session)


@count_group.command("post")
@click.argument("session_id")
@click.option("--on", "on_text", default=None, help="Date the variance is booked on.")
@click.pass_obj
def post_command(context: AppContext, session_id: str, on_text: str | None) -> None:
    """Book the variances as movements; needs an actor other than the counter."""
    signer = context.signed_in()
    on = context.clock.now().date() if on_text is None else parse_iso_date(on_text, field="on")
    with context.database.transaction() as connection:
        movements = count_posting.post(
            connection, context.clock, actor=signer, session_id=session_id, on=on
        )
        session = counts.find(connection, session_id)
    lines = [f"session   {session.id}", f"status    {session.status}"]
    lines.extend(f"movement  {movement}" for movement in movements)
    if not movements:
        lines.append("no variance to book")
    emit(
        Report(
            payload={"session": session.payload(), "movements": list(movements)},
            lines=tuple(lines),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@count_group.command("list")
@click.pass_obj
def list_command(context: AppContext) -> None:
    """Sessions that are not posted yet."""
    connection = context.database.connection
    sessions = counts.open_sessions(connection)
    rows = []
    for session in sessions:
        location = "-"
        if session.location_party_id is not None:
            party = find_party(connection, session.location_party_id)
            location = party.code if party is not None else session.location_party_id
        rows.append((session.id, location, session.status, str(len(session.lines))))
    emit(
        Report(
            payload={
                "sessions": [session.payload() for session in sessions],
                "count": len(sessions),
            },
            lines=tuple(table(("ID", "LOCATION", "STATUS", "LINES"), rows)),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@count_group.command("show")
@click.argument("session_id")
@click.pass_obj
def show_command(context: AppContext, session_id: str) -> None:
    """Show one count with its lines."""
    session = counts.find(context.database.connection, session_id)
    _show(context, session)


def _show(context: AppContext, session: counts.CountSession) -> None:
    """Render a session: where, when, and the three numbers per type."""
    connection = context.database.connection
    location = "site"
    if session.location_party_id is not None:
        party = find_party(connection, session.location_party_id)
        location = party.code if party is not None else session.location_party_id
    rows = [
        (
            require_type(connection, line.type_id).code,
            str(line.expected_quantity),
            "-" if line.counted_quantity is None else str(line.counted_quantity),
            "-" if line.variance_quantity is None else str(line.variance_quantity),
        )
        for line in session.lines
    ]
    header = [
        f"session   {session.id}",
        f"location  {location}",
        f"status    {session.status}",
    ]
    emit(
        Report(
            payload={"session": session.payload()},
            lines=tuple(header + table(("TYPE", "EXPECTED", "COUNTED", "VARIANCE"), rows)),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )
