"""A correction corrects a record, never another correction.

Undoing a movement is how the depot says "that did not happen". The reversal is a record of
its own, so a second reversal pointing at the first is a correction of a correction: the
reports that skip reversed rows drop both of them and the original movement with them, and
the day's figures lose a movement nobody meant to touch. The tool never writes such a pair,
so a row that has one was written around it.
"""

from __future__ import annotations

from tarekeep.domain.audit_chain_invariants import (
    reversals_do_not_chain,
    reversals_match_what_they_undo,
    reversals_swap_the_two_sides,
    settlement_reversals_do_not_chain,
    transfers_move_between_two_parties,
)
from tarekeep.domain.audit_settlement_invariants import (
    corrections_stay_with_their_party,
    settlement_corrections_follow_what_they_correct,
)
from tarekeep.store import Database


def test_a_healthy_ledger_passes(ledger: Database) -> None:
    with ledger.transaction() as connection:
        check = reversals_do_not_chain(connection)
    assert check.passed, check.failures


def test_a_reversal_of_a_reversal_is_a_finding(ledger: Database) -> None:
    with ledger.transaction() as connection:
        original = connection.execute(
            "SELECT id FROM movements WHERE kind = 'issue' LIMIT 1"
        ).fetchone()
        connection.execute(
            """
            INSERT INTO movements
                (id, kind, type_id, quantity, from_party_id, to_party_id, occurred_on,
                 reference, note, actor_id, recorded_at, adjust_delta, over_cap_note,
                 over_cap_by, reverses_movement_id)
            SELECT 'mov-undo', kind, type_id, quantity, to_party_id, from_party_id,
                   occurred_on, 'reversal of ' || id, note, actor_id, recorded_at,
                   adjust_delta, over_cap_note, over_cap_by, id
            FROM movements WHERE id = ?
            """,
            (original["id"],),
        )
        connection.execute(
            """
            INSERT INTO movements
                (id, kind, type_id, quantity, from_party_id, to_party_id, occurred_on,
                 reference, note, actor_id, recorded_at, adjust_delta, over_cap_note,
                 over_cap_by, reverses_movement_id)
            SELECT 'mov-chain', kind, type_id, quantity, to_party_id, from_party_id,
                   occurred_on, 'reversal of mov-undo', note, actor_id, recorded_at,
                   adjust_delta, over_cap_note, over_cap_by, id
            FROM movements WHERE id = 'mov-undo'
            """
        )
    with ledger.transaction() as connection:
        check = reversals_do_not_chain(connection)
    assert not check.passed
    assert any("mov-chain" in failure for failure in check.failures)


def test_a_receipt_correction_of_a_correction_is_a_finding(ledger: Database) -> None:
    with ledger.transaction() as connection:
        party = connection.execute("SELECT id FROM parties LIMIT 1").fetchone()["id"]
        actor = connection.execute("SELECT id FROM actors LIMIT 1").fetchone()["id"]
        connection.execute(
            """
            INSERT INTO settlements
                (id, party_id, kind, amount_cents, occurred_on, recorded_by, recorded_at)
            VALUES ('stl-000900', ?, 'collected', 2000, '2026-12-02', ?, '2026-12-02T09:00:00Z')
            """,
            (party, actor),
        )
        connection.execute(
            """
            INSERT INTO settlements
                (id, party_id, kind, amount_cents, occurred_on, reference, recorded_by,
                 recorded_at, reverses_settlement_id)
            VALUES ('stl-undo', ?, 'refunded', 2000, '2026-12-03', 'reversal of stl-000900',
                    ?, '2026-12-03T09:00:00Z', 'stl-000900')
            """,
            (party, actor),
        )
        connection.execute(
            """
            INSERT INTO settlements
                (id, party_id, kind, amount_cents, occurred_on, reference, recorded_by,
                 recorded_at, reverses_settlement_id)
            VALUES ('stl-chain', ?, 'collected', 2000, '2026-12-04', 'reversal of stl-undo',
                    ?, '2026-12-04T09:00:00Z', 'stl-undo')
            """,
            (party, actor),
        )
    with ledger.transaction() as connection:
        check = settlement_reversals_do_not_chain(connection)
    assert not check.passed
    assert any("stl-chain" in failure for failure in check.failures)


def test_a_transfer_to_the_same_party_is_a_finding(ledger: Database) -> None:
    with ledger.transaction() as connection:
        party = connection.execute("SELECT id FROM parties LIMIT 1").fetchone()["id"]
        original = connection.execute(
            "SELECT type_id, quantity, note, actor_id, recorded_at, adjust_delta, "
            "over_cap_note, over_cap_by FROM movements LIMIT 1"
        ).fetchone()
        connection.execute(
            """
            INSERT INTO movements
                (id, kind, type_id, quantity, from_party_id, to_party_id, occurred_on,
                 reference, note, actor_id, recorded_at, adjust_delta, over_cap_note,
                 over_cap_by)
            VALUES ('mov-same', 'transfer', ?, ?, ?, ?, '2026-12-05', 'transfer to self', ?,
                    ?, ?, ?, ?, ?)
            """,
            (
                original["type_id"],
                original["quantity"],
                party,
                party,
                original["note"],
                original["actor_id"],
                original["recorded_at"],
                original["adjust_delta"],
                original["over_cap_note"],
                original["over_cap_by"],
            ),
        )
    with ledger.transaction() as connection:
        check = transfers_move_between_two_parties(connection)
    assert not check.passed
    assert any("mov-same" in failure for failure in check.failures)


def test_a_reversal_of_a_different_size_is_a_finding(ledger: Database) -> None:
    with ledger.transaction() as connection:
        original = connection.execute(
            "SELECT id, kind, type_id, quantity, from_party_id, to_party_id, occurred_on, "
            "note, actor_id, recorded_at, adjust_delta, over_cap_note, over_cap_by "
            "FROM movements WHERE kind = 'issue' LIMIT 1"
        ).fetchone()
        connection.execute(
            """
            INSERT INTO movements
                (id, kind, type_id, quantity, from_party_id, to_party_id, occurred_on,
                 reference, note, actor_id, recorded_at, adjust_delta, over_cap_note,
                 over_cap_by, reverses_movement_id)
            VALUES ('mov-short', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                original["kind"],
                original["type_id"],
                original["quantity"] + 1,
                original["to_party_id"],
                original["from_party_id"],
                original["occurred_on"],
                f"reversal of {original['id']}",
                original["note"],
                original["actor_id"],
                original["recorded_at"],
                original["adjust_delta"],
                original["over_cap_note"],
                original["over_cap_by"],
                original["id"],
            ),
        )
    with ledger.transaction() as connection:
        check = reversals_match_what_they_undo(connection)
    assert not check.passed
    assert any("mov-short" in failure for failure in check.failures)


def test_a_receipt_correction_dated_before_its_receipt_is_a_finding(ledger: Database) -> None:
    with ledger.transaction() as connection:
        party = connection.execute("SELECT id FROM parties LIMIT 1").fetchone()["id"]
        actor = connection.execute("SELECT id FROM actors LIMIT 1").fetchone()["id"]
        connection.execute(
            """
            INSERT INTO settlements
                (id, party_id, kind, amount_cents, occurred_on, recorded_by, recorded_at)
            VALUES ('stl-000901', ?, 'collected', 1500, '2026-12-10', ?, '2026-12-10T09:00:00Z')
            """,
            (party, actor),
        )
        connection.execute(
            """
            INSERT INTO settlements
                (id, party_id, kind, amount_cents, occurred_on, reference, recorded_by,
                 recorded_at, reverses_settlement_id)
            VALUES ('stl-early', ?, 'refunded', 1500, '2026-12-01', 'reversal of stl-000901',
                    ?, '2026-12-11T09:00:00Z', 'stl-000901')
            """,
            (party, actor),
        )
    with ledger.transaction() as connection:
        check = settlement_corrections_follow_what_they_correct(connection)
    assert not check.passed
    assert any("stl-early" in failure for failure in check.failures)


def test_a_reversal_that_keeps_the_sides_is_a_finding(ledger: Database) -> None:
    with ledger.transaction() as connection:
        original = connection.execute(
            "SELECT id, kind, type_id, quantity, from_party_id, to_party_id, occurred_on, "
            "note, actor_id, recorded_at, adjust_delta, over_cap_note, over_cap_by "
            "FROM movements WHERE kind = 'issue' LIMIT 1"
        ).fetchone()
        connection.execute(
            """
            INSERT INTO movements
                (id, kind, type_id, quantity, from_party_id, to_party_id, occurred_on,
                 reference, note, actor_id, recorded_at, adjust_delta, over_cap_note,
                 over_cap_by, reverses_movement_id)
            VALUES ('mov-sameway', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                original["kind"],
                original["type_id"],
                original["quantity"],
                original["from_party_id"],
                original["to_party_id"],
                original["occurred_on"],
                f"reversal of {original['id']}",
                original["note"],
                original["actor_id"],
                original["recorded_at"],
                original["adjust_delta"],
                original["over_cap_note"],
                original["over_cap_by"],
                original["id"],
            ),
        )
    with ledger.transaction() as connection:
        check = reversals_swap_the_two_sides(connection)
    assert not check.passed
    assert any("mov-sameway" in failure for failure in check.failures)


def test_a_correction_on_another_customer_is_a_finding(ledger: Database) -> None:
    with ledger.transaction() as connection:
        parties = connection.execute("SELECT id FROM parties LIMIT 2").fetchall()
        actor = connection.execute("SELECT id FROM actors LIMIT 1").fetchone()["id"]
        if len(parties) == 1:
            connection.execute(
                "INSERT INTO parties (id, code, name, role, created_at, created_by) VALUES "
                "('pty-000999', 'OTHER', 'Other Bakery', 'customer', '2026-01-01T00:00:00Z', ?)",
                (actor,),
            )
            parties = connection.execute("SELECT id FROM parties LIMIT 2").fetchall()
        connection.execute(
            """
            INSERT INTO settlements
                (id, party_id, kind, amount_cents, occurred_on, recorded_by, recorded_at)
            VALUES ('stl-000902', ?, 'collected', 900, '2026-12-10', ?, '2026-12-10T09:00:00Z')
            """,
            (parties[0]["id"], actor),
        )
        connection.execute(
            """
            INSERT INTO settlements
                (id, party_id, kind, amount_cents, occurred_on, reference, recorded_by,
                 recorded_at, reverses_settlement_id)
            VALUES ('stl-wrongparty', ?, 'refunded', 900, '2026-12-11',
                    'reversal of stl-000902', ?, '2026-12-11T09:00:00Z', 'stl-000902')
            """,
            (parties[1]["id"], actor),
        )
    with ledger.transaction() as connection:
        check = corrections_stay_with_their_party(connection)
    assert not check.passed
    assert any("stl-wrongparty" in failure for failure in check.failures)
