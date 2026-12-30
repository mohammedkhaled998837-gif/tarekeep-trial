"""Reading the disputes raised against statements.

A dispute says a statement is wrong and why. Raising one, upholding it and marking
the corrected statement are writes, and they live in
:mod:`tarekeep.domain.statement_disputes`; this module answers what the commands and
the reports ask about the ones already recorded. The three state names are here
because both sides compare against them and neither may import the other.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from tarekeep.clock import from_timestamp, to_iso_date
from tarekeep.domain.statements import ISSUED
from tarekeep.errors import NotFoundError
from tarekeep.identifiers import DISPUTE
from tarekeep.spec.models import StatementDispute

OPEN = "open"
UPHELD = "upheld"
REJECTED = "rejected"


def _dispute(row: sqlite3.Row) -> StatementDispute:
    resolved_at = row["resolved_at"]
    return StatementDispute(
        id=str(row["id"]),
        statement_id=str(row["statement_id"]),
        raised_on=date.fromisoformat(str(row["raised_on"])),
        raised_by=str(row["raised_by"]),
        reason=str(row["reason"]),
        status=str(row["status"]),
        resolved_at=None if resolved_at is None else from_timestamp(str(resolved_at)),
        resolved_by=None if row["resolved_by"] is None else str(row["resolved_by"]),
        resolution_note=None if row["resolution_note"] is None else str(row["resolution_note"]),
        corrected_by=None if row["corrected_by"] is None else str(row["corrected_by"]),
    )


def _statement_row(connection: sqlite3.Connection, statement_id: str) -> sqlite3.Row:
    row: sqlite3.Row | None = connection.execute(
        "SELECT id, party_id, period_start, period_end, status FROM statements WHERE id = ?",
        (statement_id,),
    ).fetchone()
    if row is None:
        raise NotFoundError(
            f"no statement matches {statement_id}",
            code="statement.not_found",
            statement_id=statement_id,
        )
    return row


def find_dispute(connection: sqlite3.Connection, reference: str) -> StatementDispute | None:
    """Resolve a dispute by identifier, or by its number without the prefix."""
    needle = reference.strip().lower()
    if not needle:
        return None
    row: sqlite3.Row | None = connection.execute(
        "SELECT * FROM statement_disputes WHERE lower(id) = ?", (needle,)
    ).fetchone()
    if row is None and needle.isdigit():
        row = connection.execute(
            "SELECT * FROM statement_disputes WHERE id = ?",
            (f"{DISPUTE}-{int(needle):06d}",),
        ).fetchone()
    return None if row is None else _dispute(row)


def require_dispute(connection: sqlite3.Connection, reference: str) -> StatementDispute:
    """Resolve a dispute or refuse the reference."""
    found = find_dispute(connection, reference)
    if found is None:
        raise NotFoundError(
            f"no dispute matches {reference}",
            code="dispute.not_found",
            reference=reference,
        )
    return found


def disputes(
    connection: sqlite3.Connection,
    *,
    status: str | None = None,
    party_id: str | None = None,
) -> list[StatementDispute]:
    """Disputes, newest first, optionally for one status or one party."""
    conditions: list[str] = []
    parameters: list[object] = []
    if status is not None:
        conditions.append("d.status = ?")
        parameters.append(status)
    if party_id is not None:
        conditions.append("s.party_id = ?")
        parameters.append(party_id)
    where = "" if not conditions else "WHERE " + " AND ".join(conditions)
    rows = connection.execute(
        f"""
        SELECT d.* FROM statement_disputes AS d
        JOIN statements AS s ON s.id = d.statement_id
        {where}
        ORDER BY d.raised_on DESC, d.id DESC
        """,
        tuple(parameters),
    ).fetchall()
    return [_dispute(row) for row in rows]


def open_count(connection: sqlite3.Connection) -> int:
    """How many claims are still waiting for a decision."""
    row = connection.execute(
        "SELECT count(*) FROM statement_disputes WHERE status = ?", (OPEN,)
    ).fetchone()
    return int(row[0])


def needing_correction(connection: sqlite3.Connection) -> list[StatementDispute]:
    """Upheld disputes whose statement has not been replaced yet.

    Upholding says the figures were wrong; until the corrected statement exists the
    customer still holds the wrong one, so this is the follow-up list.
    """
    rows = connection.execute(
        """
        SELECT d.* FROM statement_disputes AS d
        JOIN statements AS s ON s.id = d.statement_id
        WHERE d.status = ? AND d.corrected_by IS NULL AND s.status = ?
        ORDER BY d.raised_on
        """,
        (UPHELD, ISSUED),
    ).fetchall()
    return [_dispute(row) for row in rows]


def party_of(connection: sqlite3.Connection, statement_id: str) -> str:
    """The party a disputed statement was issued to."""
    row = connection.execute(
        "SELECT party_id FROM statements WHERE id = ?", (statement_id,)
    ).fetchone()
    if row is None:  # pragma: no cover - the foreign key keeps the row
        raise NotFoundError(
            "the statement behind this dispute is gone",
            code="statement.not_found",
            statement_id=statement_id,
        )
    return str(row["party_id"])


def reason_for_correction(connection: sqlite3.Connection, dispute: StatementDispute) -> str:
    """The reason a corrected statement carries when it answers a dispute.

    The correction is asked for by the claim and decided by the resolution, so the
    replacement statement records both rather than a reason typed again by hand.
    """
    statement = _statement_row(connection, dispute.statement_id)
    decision = dispute.resolution_note or "customer's claim upheld"
    return (
        f"dispute {dispute.id} upheld on statement {statement['id']} "
        f"({to_iso_date(dispute.raised_on)}): {dispute.reason} - {decision}"
    )
