"""Every recorded change names a signer on file.

The trail is the control: "who did this" is the whole of what it is for. An event with no
signer is a change nobody can be asked about, which is the same as no record at all.
"""

from __future__ import annotations

from tarekeep.domain.audit_record_invariants import every_change_names_a_signer
from tarekeep.store import Database


def test_a_healthy_ledger_passes(ledger: Database) -> None:
    with ledger.transaction() as connection:
        check = every_change_names_a_signer(connection)
    assert check.passed, check.failures


def test_an_event_with_no_signer_is_a_finding(ledger: Database) -> None:
    raw = ledger.connection
    raw.execute("PRAGMA foreign_keys = OFF")
    raw.execute(
        "UPDATE audit_events SET actor_id = '' WHERE position = "
        "(SELECT MIN(position) FROM audit_events)"
    )
    raw.commit()
    raw.execute("PRAGMA foreign_keys = ON")
    with ledger.transaction() as connection:
        check = every_change_names_a_signer(connection)
    assert not check.passed
    assert any("names no actor" in failure for failure in check.failures)
