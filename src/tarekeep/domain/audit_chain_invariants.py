"""A correction corrects a record, never another correction.

Undoing a movement is how the depot says "that did not happen". A reversal row is a record of
its own, so a second reversal pointing at the first one is a correction of a correction: the
reports that skip reversed rows would drop both and the day's figures would quietly lose the
original movement as well. The tool never writes such a pair, so a row that has one was
written around it.
"""

from __future__ import annotations

import sqlite3

from tarekeep.domain.audit_invariants import Check
from tarekeep.domain.statement_audit import transfer_sides


def reversals_do_not_chain(connection: sqlite3.Connection) -> Check:
    """No reversal points at a row that is itself a reversal."""
    rows = connection.execute(
        """
        SELECT r.id AS reversal_id, r.reverses_movement_id AS pointed_at,
               o.reverses_movement_id AS pointed_at_is_a_reversal_of
        FROM movements AS r
        JOIN movements AS o ON o.id = r.reverses_movement_id
        WHERE o.reverses_movement_id IS NOT NULL
        ORDER BY r.id
        """
    ).fetchall()
    failures = tuple(
        f"{row['reversal_id']} undoes {row['pointed_at']}, which itself undoes "
        f"{row['pointed_at_is_a_reversal_of']}"
        for row in rows
    )
    total = connection.execute(
        "SELECT count(*) FROM movements WHERE reverses_movement_id IS NOT NULL"
    ).fetchone()[0]
    return Check(
        name="reversals_do_not_chain",
        description="no correction undoes another correction",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def settlement_reversals_do_not_chain(connection: sqlite3.Connection) -> Check:
    """No correction undoes another correction of the deposit money either.

    The same rule as the movements, on the cash side: a reversal of a reversal leaves the
    receipt it started from counted as live money by the reports that skip corrected rows.
    """
    rows = connection.execute(
        """
        SELECT r.id AS reversal_id, r.reverses_settlement_id AS pointed_at,
               o.reverses_settlement_id AS pointed_at_is_a_reversal_of
        FROM settlements AS r
        JOIN settlements AS o ON o.id = r.reverses_settlement_id
        WHERE o.reverses_settlement_id IS NOT NULL
        ORDER BY r.id
        """
    ).fetchall()
    failures = tuple(
        f"{row['reversal_id']} undoes {row['pointed_at']}, which itself undoes "
        f"{row['pointed_at_is_a_reversal_of']}"
        for row in rows
    )
    total = connection.execute(
        "SELECT count(*) FROM settlements WHERE reverses_settlement_id IS NOT NULL"
    ).fetchone()[0]
    return Check(
        name="settlement_reversals_do_not_chain",
        description="no receipt correction undoes another correction",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def transfers_move_between_two_parties(connection: sqlite3.Connection) -> Check:
    """A transfer leaves one customer for another, so the two sides are never the same party.

    The tool refuses a transfer that names the same party on both sides, but a row written
    around it takes stock out and puts it back on the same balance: the movement is counted
    twice in the day's traffic and the customer's holdings are rewritten for nothing. A
    transfer between two records that were merged later moved stock when it was written.
    """
    rows = connection.execute(
        """
        SELECT id AS movement_id, from_party_id AS from_party, to_party_id AS to_party
        FROM movements
        WHERE kind = 'transfer'
          AND from_party_id IS NOT NULL
          AND from_party_id = to_party_id
        ORDER BY id
        """
    ).fetchall()
    merged = transfer_sides(connection)
    failures = tuple(
        f"{row['movement_id']} transfers from {row['from_party']} to itself"
        for row in rows
        if row["movement_id"] not in merged
    )
    total = connection.execute("SELECT count(*) FROM movements WHERE kind = 'transfer'").fetchone()[
        0
    ]
    return Check(
        name="transfers_move_between_two_parties",
        description="every transfer names two different parties",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def reversals_match_what_they_undo(connection: sqlite3.Connection) -> Check:
    """A correction carries the same stock type and quantity as the movement it undoes.

    A reversal of a different size or type does not cancel anything: the original stays on the
    day's traffic and the correction takes a second, different slice of stock out of the
    balance. The tool writes the pair from one row, so a mismatch was written around it.
    """
    rows = connection.execute(
        """
        SELECT r.id AS reversal_id, r.type_id AS reversal_type, r.quantity AS reversal_qty,
               o.id AS original_id, o.type_id AS original_type, o.quantity AS original_qty
        FROM movements AS r
        JOIN movements AS o ON o.id = r.reverses_movement_id
        WHERE r.type_id != o.type_id OR r.quantity != o.quantity
        ORDER BY r.id
        """
    ).fetchall()
    failures = tuple(
        f"{row['reversal_id']} undoes {row['original_id']} with "
        f"{row['reversal_qty']} of {row['reversal_type']} against "
        f"{row['original_qty']} of {row['original_type']}"
        for row in rows
    )
    total = connection.execute(
        "SELECT count(*) FROM movements WHERE reverses_movement_id IS NOT NULL"
    ).fetchone()[0]
    return Check(
        name="reversals_match_what_they_undo",
        description="every correction is the same stock and size as the movement it undoes",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def reversals_swap_the_two_sides(connection: sqlite3.Connection) -> Check:
    """A correction moves the stock back, so the two parties trade places.

    A reversal that keeps the sides the original had takes stock out of a balance that never
    received it and leaves the customer it was meant to clear still holding the crates. The
    tool writes the pair with the sides swapped, so a row that does not was written around it.
    """
    rows = connection.execute(
        """
        SELECT r.id AS reversal_id, r.from_party_id AS reversal_from,
               r.to_party_id AS reversal_to, o.id AS original_id
        FROM movements AS r
        JOIN movements AS o ON o.id = r.reverses_movement_id
        WHERE IFNULL(r.from_party_id, '') != IFNULL(o.to_party_id, '')
           OR IFNULL(r.to_party_id, '') != IFNULL(o.from_party_id, '')
        ORDER BY r.id
        """
    ).fetchall()
    failures = tuple(
        f"{row['reversal_id']} moves {row['reversal_from']} to {row['reversal_to']}, "
        f"which is not the other way round from {row['original_id']}"
        for row in rows
    )
    total = connection.execute(
        "SELECT count(*) FROM movements WHERE reverses_movement_id IS NOT NULL"
    ).fetchone()[0]
    return Check(
        name="reversals_swap_the_two_sides",
        description="every correction moves the stock back the way it came",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )
