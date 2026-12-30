"""Two writers, one ledger: the transaction boundary has to hold.

The domain layer assumes it is the only writer inside a transaction, and the
store makes that true with ``BEGIN IMMEDIATE``: the write lock is taken before
the first read of a check-then-write rule. These tests hold one writer open and
show what the second writer sees.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import movements
from tarekeep.domain.container_types import create_type
from tarekeep.domain.containers import register
from tarekeep.domain.parties import create_party
from tarekeep.errors import RuleViolation
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database

JANUARY = date(2026, 1, 1)
SHORT_BUSY_TIMEOUT_MS = 100


@pytest.fixture
def second_writer(database: Database, clock: FixedClock) -> Iterator[Database]:
    """A second connection to the same file, with a short lock timeout."""
    other = Database.open(database.path, clock)
    other.connection.execute(f"PRAGMA busy_timeout = {SHORT_BUSY_TIMEOUT_MS}")
    try:
        yield other
    finally:
        other.close()


@pytest.fixture
def one_keg(database: Database, clock: FixedClock, supervisor: Actor) -> Actor:
    with database.transaction() as connection:
        create_type(
            connection,
            clock,
            actor=supervisor,
            code="KEG50",
            name="Fifty litre keg",
            tracking=Tracking.SERIAL,
            deposit_cents=3000,
            effective_from=JANUARY,
        )
        create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        create_party(
            connection, clock, actor=supervisor, code="BETA", name="Beta", role=PartyRole.CUSTOMER
        )
        register(
            connection,
            clock,
            actor=supervisor,
            serial="K-1",
            type_reference="KEG50",
            acquired_on=JANUARY,
        )
    return supervisor


def test_a_second_writer_cannot_read_inside_the_first_writers_lock(
    database: Database, second_writer: Database, clock: FixedClock, one_keg: Actor
) -> None:
    with database.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=one_keg,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1",),
        )
        with pytest.raises(sqlite3.OperationalError):
            second_writer.connection.execute("BEGIN IMMEDIATE")


def test_the_second_writer_sees_the_committed_issue(
    database: Database, second_writer: Database, clock: FixedClock, one_keg: Actor
) -> None:
    with database.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=one_keg,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1",),
        )
    with second_writer.transaction() as connection, pytest.raises(RuleViolation) as caught:
        movements.issue(
            connection,
            clock,
            actor=one_keg,
            type_reference="KEG50",
            party_reference="BETA",
            occurred_on=JANUARY,
            serials=("K-1",),
        )
    assert caught.value.code == "container.not_available"


def test_a_rolled_back_issue_leaves_the_container_available(
    database: Database, second_writer: Database, clock: FixedClock, one_keg: Actor
) -> None:
    with pytest.raises(RuntimeError), database.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=one_keg,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1",),
        )
        raise RuntimeError("the operator changed their mind")
    with second_writer.transaction() as connection:
        issued = movements.issue(
            connection,
            clock,
            actor=one_keg,
            type_reference="KEG50",
            party_reference="BETA",
            occurred_on=JANUARY,
            serials=("K-1",),
        )
    assert issued.to_party_id is not None


def test_only_one_issue_of_the_same_container_can_succeed(
    database: Database, second_writer: Database, clock: FixedClock, one_keg: Actor
) -> None:
    """Two writers, one container: the second must be refused, not duplicated."""
    with database.transaction() as first:
        movements.issue(
            first,
            clock,
            actor=one_keg,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1",),
        )
        try:
            with second_writer.transaction() as second:
                movements.issue(
                    second,
                    clock,
                    actor=one_keg,
                    type_reference="KEG50",
                    party_reference="BETA",
                    occurred_on=JANUARY,
                    serials=("K-1",),
                )
        except (sqlite3.OperationalError, RuleViolation):
            pass
    issued = database.connection.execute(
        "SELECT count(*) FROM movements WHERE kind = 'issue'"
    ).fetchone()[0]
    assert issued == 1
