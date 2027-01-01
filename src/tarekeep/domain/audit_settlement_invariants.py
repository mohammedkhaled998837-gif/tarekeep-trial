"""Settlements are corrected once, and a correction undoes a receipt rather than another correction.

The tool writes one correction against a receipt. A correction of a correction leaves the
original receipt on the book with nothing taken back from it, and the balance the reports read
is the sum of three rows nobody can explain from the paper.
"""

from __future__ import annotations

import sqlite3

from tarekeep.domain.audit_invariants import Check
from tarekeep.money import format_cents


def corrections_reverse_a_receipt(connection: sqlite3.Connection) -> Check:
    """Every correction reverses a row that is not itself a correction."""
    rows = connection.execute(
        """
        SELECT c.id AS correction_id, o.id AS original_id
        FROM settlements AS c
        JOIN settlements AS o ON o.id = c.reverses_settlement_id
        WHERE o.reverses_settlement_id IS NOT NULL
        ORDER BY c.id
        """
    ).fetchall()
    failures = tuple(
        f"{row['correction_id']} corrects {row['original_id']}, which is itself a correction"
        for row in rows
    )
    total = connection.execute(
        "SELECT count(*) FROM settlements WHERE reverses_settlement_id IS NOT NULL"
    ).fetchone()[0]
    return Check(
        name="corrections_reverse_a_receipt",
        description="every correction reverses a receipt rather than another correction",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def corrections_are_the_same_size_as_what_they_undo(connection: sqlite3.Connection) -> Check:
    """A correction takes back the amount the receipt it names took.

    The tool writes a correction for the whole receipt. A correction for part of it leaves the
    receipt's remaining money on the book with no row to explain it, and the balance the
    reports read is a figure no one can rebuild from the paper.
    """
    rows = connection.execute(
        """
        SELECT c.id AS correction_id, c.amount_cents AS correction_cents,
               o.amount_cents AS original_cents
        FROM settlements AS c
        JOIN settlements AS o ON o.id = c.reverses_settlement_id
        WHERE c.amount_cents != o.amount_cents
        ORDER BY c.id
        """
    ).fetchall()
    failures = tuple(
        f"{row['correction_id']}: {format_cents(row['correction_cents'])} against a receipt of "
        f"{format_cents(row['original_cents'])}"
        for row in rows
    )
    total = connection.execute(
        "SELECT count(*) FROM settlements WHERE reverses_settlement_id IS NOT NULL"
    ).fetchone()[0]
    return Check(
        name="corrections_are_the_same_size_as_what_they_undo",
        description="every correction takes back the amount its receipt took",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def settlement_corrections_follow_what_they_correct(
    connection: sqlite3.Connection,
) -> Check:
    """A correction of a receipt is dated on or after the receipt it takes back.

    The tool refuses a correction that runs backwards, because every report that puts the
    receipt and its correction in date order reads the fix before the mistake and the day's
    cash comes out in the wrong month. A row that does it anyway was written around the
    refusal, and the period it lands in is not the period that was reported.
    """
    rows = connection.execute(
        """
        SELECT c.id AS correction_id, c.occurred_on AS correction_on,
               o.id AS original_id, o.occurred_on AS original_on
        FROM settlements AS c
        JOIN settlements AS o ON o.id = c.reverses_settlement_id
        WHERE c.occurred_on < o.occurred_on
        ORDER BY c.id
        """
    ).fetchall()
    failures = tuple(
        f"{row['correction_id']} on {row['correction_on']} takes back "
        f"{row['original_id']} from {row['original_on']}"
        for row in rows
    )
    total = connection.execute(
        "SELECT count(*) FROM settlements WHERE reverses_settlement_id IS NOT NULL"
    ).fetchone()[0]
    return Check(
        name="settlement_corrections_follow_what_they_correct",
        description="every receipt correction is dated on or after the receipt",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def corrections_stay_with_their_party(connection: sqlite3.Connection) -> Check:
    """A correction takes money back from the customer the receipt took it from.

    Cash is held against a party, so a correction written on a different party's balance
    leaves the receipt's customer holding money that was never given back and puts the same
    amount on someone who never paid it. The tool writes the correction from the receipt's
    own row, so a mismatch was written around it.
    """
    rows = connection.execute(
        """
        SELECT c.id AS correction_id, c.party_id AS correction_party,
               o.id AS original_id, o.party_id AS original_party
        FROM settlements AS c
        JOIN settlements AS o ON o.id = c.reverses_settlement_id
        WHERE c.party_id != o.party_id
        ORDER BY c.id
        """
    ).fetchall()
    failures = tuple(
        f"{row['correction_id']} takes back {row['original_id']} on "
        f"{row['correction_party']} instead of {row['original_party']}"
        for row in rows
    )
    total = connection.execute(
        "SELECT count(*) FROM settlements WHERE reverses_settlement_id IS NOT NULL"
    ).fetchone()[0]
    return Check(
        name="corrections_stay_with_their_party",
        description="every receipt correction is written on the receipt's customer",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )
