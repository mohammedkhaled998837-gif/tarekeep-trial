"""Cycle counts: what was found, what that costs, and who may sign it off."""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import count_posting, counts, movements
from tarekeep.domain.container_types import create_type
from tarekeep.domain.holding_queries import exposure_cents
from tarekeep.domain.parties import create_party
from tarekeep.domain.pool_balances import balance_at
from tarekeep.errors import InputError, NotFoundError, RuleViolation
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor, ContainerType, Party
from tarekeep.store import Database

JANUARY = date(2026, 1, 1)
COUNT_DAY = date(2026, 2, 1)
AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


@pytest.fixture
def site(database: Database, clock: FixedClock, supervisor: Actor) -> ContainerType:
    """A pooled type with 100 crates on the operator's site."""
    with database.transaction() as connection:
        crate = create_type(
            connection,
            clock,
            actor=supervisor,
            code="CRATE",
            name="Bakery crate",
            tracking=Tracking.POOLED,
            deposit_cents=500,
            effective_from=JANUARY,
        )
        connection.execute(
            "INSERT INTO pool_balances (type_id, party_id, quantity) VALUES (?, NULL, 100)",
            (crate.id,),
        )
    return crate


@pytest.fixture
def customer_holding(
    database: Database, clock: FixedClock, supervisor: Actor, site: ContainerType
) -> Party:
    """A customer holding 40 crates, issued at 5.00 each."""
    with database.transaction() as connection:
        customer = create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=JANUARY,
            quantity=40,
        )
    return customer


def test_a_short_count_at_the_site_is_booked_as_an_adjustment(
    database: Database,
    clock: FixedClock,
    supervisor: Actor,
    second_supervisor: Actor,
    site: ContainerType,
) -> None:
    with database.transaction() as connection:
        session = counts.open_session(
            connection,
            clock,
            actor=supervisor,
            location_reference=None,
            type_references=("CRATE",),
        )
        assert session.lines[0].expected_quantity == 100
        counts.record(
            connection, actor=supervisor, session_id=session.id, type_reference="CRATE", counted=95
        )
        closed = counts.close_session(connection, clock, actor=supervisor, session_id=session.id)
        assert closed.lines[0].variance_quantity == -5
        booked = count_posting.post(
            connection, clock, actor=second_supervisor, session_id=session.id, on=COUNT_DAY
        )
    assert len(booked) == 1
    assert balance_at(database.connection, type_id=site.id, party_id=None) == 95
    row = database.connection.execute(
        "SELECT kind, quantity FROM movements WHERE id = ?", (booked[0],)
    ).fetchone()
    assert row["kind"] == "adjust"
    assert row["quantity"] == 5


def test_a_short_count_at_a_customer_forfeits_the_deposit(
    database: Database,
    clock: FixedClock,
    supervisor: Actor,
    second_supervisor: Actor,
    customer_holding: Party,
) -> None:
    with database.transaction() as connection:
        session = counts.open_session(
            connection,
            clock,
            actor=supervisor,
            location_reference="ACME",
            type_references=("CRATE",),
        )
        counts.record(
            connection, actor=supervisor, session_id=session.id, type_reference="CRATE", counted=35
        )
        counts.close_session(connection, clock, actor=supervisor, session_id=session.id)
        booked = count_posting.post(
            connection, clock, actor=second_supervisor, session_id=session.id, on=COUNT_DAY
        )
    assert exposure_cents(database.connection, party_id=customer_holding.id) == 35 * 500
    row = database.connection.execute(
        "SELECT kind, quantity FROM movements WHERE id = ?", (booked[0],)
    ).fetchone()
    assert row["kind"] == "loss"
    assert row["quantity"] == 5


def test_a_long_count_at_a_customer_opens_a_holding(
    database: Database,
    clock: FixedClock,
    supervisor: Actor,
    second_supervisor: Actor,
    customer_holding: Party,
) -> None:
    with database.transaction() as connection:
        session = counts.open_session(
            connection,
            clock,
            actor=supervisor,
            location_reference="ACME",
            type_references=("CRATE",),
        )
        counts.record(
            connection, actor=supervisor, session_id=session.id, type_reference="CRATE", counted=44
        )
        counts.close_session(connection, clock, actor=supervisor, session_id=session.id)
        booked = count_posting.post(
            connection, clock, actor=second_supervisor, session_id=session.id, on=COUNT_DAY
        )
    assert exposure_cents(database.connection, party_id=customer_holding.id) == 44 * 500
    row = database.connection.execute(
        "SELECT kind, quantity FROM movements WHERE id = ?", (booked[0],)
    ).fetchone()
    assert row["kind"] == "issue"
    assert row["quantity"] == 4


def test_the_counter_cannot_post_their_own_count(
    database: Database, clock: FixedClock, supervisor: Actor, site: ContainerType
) -> None:
    with database.transaction() as connection:
        session = counts.open_session(
            connection,
            clock,
            actor=supervisor,
            location_reference=None,
            type_references=("CRATE",),
        )
        counts.record(
            connection, actor=supervisor, session_id=session.id, type_reference="CRATE", counted=99
        )
        counts.close_session(connection, clock, actor=supervisor, session_id=session.id)
        with pytest.raises(RuleViolation) as caught:
            count_posting.post(
                connection, clock, actor=supervisor, session_id=session.id, on=COUNT_DAY
            )
    assert caught.value.code == "count.segregation_of_duties"


def test_an_incomplete_count_cannot_be_closed(
    database: Database, clock: FixedClock, supervisor: Actor, site: ContainerType
) -> None:
    with database.transaction() as connection:
        session = counts.open_session(
            connection,
            clock,
            actor=supervisor,
            location_reference=None,
            type_references=("CRATE",),
        )
        with pytest.raises(RuleViolation) as caught:
            counts.close_session(connection, clock, actor=supervisor, session_id=session.id)
    assert caught.value.code == "count.incomplete"


def test_a_serial_type_cannot_be_counted_in_a_pool(
    database: Database, clock: FixedClock, supervisor: Actor, site: ContainerType
) -> None:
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
        with pytest.raises(RuleViolation) as caught:
            counts.open_session(
                connection,
                clock,
                actor=supervisor,
                location_reference=None,
                type_references=("KEG50",),
            )
    assert caught.value.code == "count.serial_unsupported"


def test_a_type_can_only_appear_once_in_a_count(
    database: Database, clock: FixedClock, supervisor: Actor, site: ContainerType
) -> None:
    with database.transaction() as connection, pytest.raises(InputError) as caught:
        counts.open_session(
            connection,
            clock,
            actor=supervisor,
            location_reference=None,
            type_references=("CRATE", "CRATE"),
        )
    assert caught.value.code == "count.duplicate_type"


def test_a_posted_count_cannot_be_posted_again(
    database: Database,
    clock: FixedClock,
    supervisor: Actor,
    second_supervisor: Actor,
    site: ContainerType,
) -> None:
    with database.transaction() as connection:
        session = counts.open_session(
            connection,
            clock,
            actor=supervisor,
            location_reference=None,
            type_references=("CRATE",),
        )
        counts.record(
            connection, actor=supervisor, session_id=session.id, type_reference="CRATE", counted=98
        )
        counts.close_session(connection, clock, actor=supervisor, session_id=session.id)
        count_posting.post(
            connection, clock, actor=second_supervisor, session_id=session.id, on=COUNT_DAY
        )
        with pytest.raises(RuleViolation) as caught:
            count_posting.post(
                connection, clock, actor=second_supervisor, session_id=session.id, on=COUNT_DAY
            )
    assert caught.value.code == "count.not_closed"


def test_an_unknown_session_is_a_refusal(database: Database) -> None:
    with pytest.raises(NotFoundError) as caught:
        counts.find(database.connection, "cnt-000404")
    assert caught.value.code == "count.unknown"


def test_a_clean_count_books_nothing(
    database: Database,
    clock: FixedClock,
    supervisor: Actor,
    second_supervisor: Actor,
    site: ContainerType,
) -> None:
    with database.transaction() as connection:
        session = counts.open_session(
            connection,
            clock,
            actor=supervisor,
            location_reference=None,
            type_references=("CRATE",),
        )
        counts.record(
            connection, actor=supervisor, session_id=session.id, type_reference="CRATE", counted=100
        )
        counts.close_session(connection, clock, actor=supervisor, session_id=session.id)
        booked = count_posting.post(
            connection, clock, actor=second_supervisor, session_id=session.id, on=COUNT_DAY
        )
    assert booked == ()


def test_a_negative_count_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor, site: ContainerType
) -> None:
    with database.transaction() as connection:
        session = counts.open_session(
            connection,
            clock,
            actor=supervisor,
            location_reference=None,
            type_references=("CRATE",),
        )
        with pytest.raises(InputError) as caught:
            counts.record(
                connection,
                actor=supervisor,
                session_id=session.id,
                type_reference="CRATE",
                counted=-1,
            )
    assert caught.value.code == "count.negative"


def test_an_unknown_location_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor, site: ContainerType
) -> None:
    with database.transaction() as connection, pytest.raises(NotFoundError) as caught:
        counts.open_session(
            connection,
            clock,
            actor=supervisor,
            location_reference="GHOST",
            type_references=("CRATE",),
        )
    assert caught.value.code == "party.unknown"


def test_a_count_without_types_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor, site: ContainerType
) -> None:
    with database.transaction() as connection, pytest.raises(InputError) as caught:
        counts.open_session(
            connection, clock, actor=supervisor, location_reference=None, type_references=()
        )
    assert caught.value.code == "count.no_types"


def test_an_operator_may_not_open_a_count(
    database: Database, clock: FixedClock, operator: Actor, site: ContainerType
) -> None:
    with database.transaction() as connection, pytest.raises(RuleViolation) as caught:
        counts.open_session(
            connection,
            clock,
            actor=operator,
            location_reference=None,
            type_references=("CRATE",),
        )
    assert caught.value.code == "actor.not_permitted"
