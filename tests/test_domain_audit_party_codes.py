"""Two accounts one keystroke apart.

The desk finds a customer by typing the code and the lookup ignores case. Two rows that
differ only in case are two accounts: the stock goes against one and the money against the
other, and neither statement is right.
"""

from __future__ import annotations

from tarekeep.domain.audit_record_invariants import party_codes_are_unique
from tarekeep.store import Database


def test_a_healthy_ledger_passes(ledger: Database) -> None:
    with ledger.transaction() as connection:
        check = party_codes_are_unique(connection)
    assert check.passed, check.failures


def test_a_second_party_one_letter_apart_is_a_finding(ledger: Database) -> None:
    with ledger.transaction() as connection:
        connection.execute(
            """
            INSERT INTO parties (id, code, name, role, active, phone, email, address,
                                 created_at, created_by)
            SELECT 'pty-dup', lower(code), 'Copy of ' || name, role, active, phone, email,
                   address, created_at, created_by
            FROM parties WHERE code = 'ACME'
            """
        )
    with ledger.transaction() as connection:
        check = party_codes_are_unique(connection)
    assert not check.passed
    assert any("acme" in failure for failure in check.failures)
