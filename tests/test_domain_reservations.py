"""Promises of pooled stock: capacity, closure and lapse."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import (
    overview,
    promise_outcomes,
    reservation_capacity,
    reservation_closing,
    reservations,
)
from tarekeep.domain.container_types import create_type
from tarekeep.domain.movements import intake, issue
from tarekeep.domain.parties import create_party
from tarekeep.errors import InputError, NotFoundError, RuleViolation
from tarekeep.spec.enums import PartyRole, ReservationStatus, Tracking
from tarekeep.spec.models import Actor, Reservation
from tarekeep.store import Database

TODAY = date(2026, 12, 27)


@pytest.fixture
def depot(database: Database, clock: FixedClock, supervisor: Actor) -> Database:
    """Sixty crates on site, one crate type, two customers."""
    with database.transaction() as connection:
        create_type(
            connection,
            clock,
            actor=supervisor,
            code="CRATE",
            name="Bakery crate",
            tracking=Tracking.POOLED,
            deposit_cents=500,
            effective_from=date(2026, 1, 1),
        )
        for code, name in (("ACME", "Acme Bakeries"), ("BORE", "Borealis Foods")):
            create_party(
                connection,
                clock,
                actor=supervisor,
                code=code,
                name=name,
                role=PartyRole.CUSTOMER,
            )
        intake(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            occurred_on=date(2026, 12, 20),
            quantity=60,
        )
    return database


def _promise(
    depot: Database,
    clock: FixedClock,
    actor: Actor,
    *,
    party: str = "ACME",
    quantity: int = 40,
    pickup_in_days: int = 3,
    hold_for_days: int | None = None,
) -> Reservation:
    pickup = TODAY + timedelta(days=pickup_in_days)
    expiry = None if hold_for_days is None else pickup + timedelta(days=hold_for_days)
    with depot.transaction() as connection:
        return reservations.create_reservation(
            connection,
            clock,
            actor=actor,
            party_reference=party,
            type_reference="CRATE",
            quantity=quantity,
            pickup_on=pickup,
            expires_on=expiry,
        )


def test_a_promise_is_recorded_with_its_own_identifier(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    promised = _promise(depot, clock, supervisor)

    assert promised.id.startswith("rsv-")
    assert promised.status is ReservationStatus.OPEN
    assert promised.quantity == 40
    assert promised.expires_on == promised.pickup_on


def test_the_promise_holds_back_capacity_from_the_next_one(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _promise(depot, clock, supervisor, quantity=40)

    with depot.transaction() as connection:
        free = reservation_capacity.free_quantity(
            connection, type_id=promised_type(depot), as_of=TODAY
        )

    assert free == 20


def promised_type(depot: Database) -> str:
    row = depot.connection.execute("SELECT id FROM container_types WHERE code = 'CRATE'").fetchone()
    return str(row["id"])


def test_a_promise_beyond_the_free_pool_is_refused(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _promise(depot, clock, supervisor, quantity=50)

    with pytest.raises(RuleViolation) as raised:
        _promise(depot, clock, supervisor, party="BORE", quantity=20)

    assert raised.value.code == "reservation.over_capacity"
    assert raised.value.details["free"] == 10


def test_a_pickup_in_the_past_is_refused(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with pytest.raises(InputError) as raised:
        _promise(depot, clock, supervisor, pickup_in_days=-1)

    assert raised.value.code == "input.pickup_in_past"


def test_a_hold_cannot_lapse_before_the_pickup(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection, pytest.raises(InputError) as raised:
        reservations.create_reservation(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            type_reference="CRATE",
            quantity=5,
            pickup_on=date(2026, 12, 30),
            expires_on=date(2026, 12, 29),
        )

    assert raised.value.code == "input.expiry_before_pickup"


def test_an_inactive_party_cannot_be_promised_stock(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        connection.execute("UPDATE parties SET active = 0 WHERE code = 'ACME'")

    with pytest.raises(RuleViolation):
        _promise(depot, clock, supervisor)


def test_a_promise_can_be_fulfilled_once(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    promised = _promise(depot, clock, supervisor)

    with depot.transaction() as connection:
        kept = reservation_closing.fulfil_reservation(
            connection,
            clock,
            actor=supervisor,
            reference=promised.id,
            note="collected",
            by_hand=True,
        )
        assert kept.status is ReservationStatus.FULFILLED
        assert kept.close_note == "collected"
        assert kept.closed_at == clock.now()

        with pytest.raises(RuleViolation) as raised:
            reservation_closing.fulfil_reservation(
                connection, clock, actor=supervisor, reference=promised.id
            )

    assert raised.value.code == "reservation.already_closed"


def test_cancelling_gives_the_capacity_back(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    first = _promise(depot, clock, supervisor, quantity=50)

    with depot.transaction() as connection:
        reservation_closing.cancel_reservation(
            connection, clock, actor=supervisor, reference=first.id, reason="order dropped"
        )
        free = reservation_capacity.free_quantity(
            connection, type_id=promised_type(depot), as_of=TODAY
        )

    assert free == 60
    assert _promise(depot, clock, supervisor, party="BORE", quantity=50).quantity == 50


def test_a_lapsed_promise_stops_holding_capacity_before_it_is_swept(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    promised = _promise(depot, clock, supervisor, quantity=60)
    later = date(2026, 12, 31)

    with depot.transaction() as connection:
        assert (
            reservation_capacity.reserved_quantity(
                connection, type_id=promised_type(depot), as_of=later
            )
            == 0
        )
        assert (
            reservation_capacity.free_quantity(
                connection, type_id=promised_type(depot), as_of=later
            )
            == 60
        )

    assert promised.status is ReservationStatus.OPEN


def test_the_sweep_writes_the_lapse_down(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    promised = _promise(depot, clock, supervisor, quantity=10)
    clock.advance(60 * 60 * 24 * 5)

    with depot.transaction() as connection:
        expired = reservation_closing.expire_due(connection, clock, actor=supervisor)
        again = reservation_closing.expire_due(connection, clock, actor=supervisor)

    assert [item.id for item in expired] == [promised.id]
    assert expired[0].status is ReservationStatus.EXPIRED
    assert again == []


def test_a_lapsed_promise_cannot_be_fulfilled(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    promised = _promise(depot, clock, supervisor)
    clock.advance(60 * 60 * 24 * 5)

    with depot.transaction() as connection, pytest.raises(RuleViolation) as raised:
        reservation_closing.fulfil_reservation(
            connection, clock, actor=supervisor, reference=promised.id
        )

    assert raised.value.code == "reservation.lapsed"


def test_capacity_lists_every_type_with_what_is_left(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _promise(depot, clock, supervisor, quantity=25)

    rows = reservation_capacity.capacity(depot.connection, as_of=TODAY)

    assert rows == [
        {
            "type_id": promised_type(depot),
            "type_code": "CRATE",
            "type_name": "Bakery crate",
            "tracking": "pooled",
            "on_site": 60,
            "reserved": 25,
            "free": 35,
        }
    ]


def test_a_reference_can_be_the_number_alone(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    promised = _promise(depot, clock, supervisor)
    number = promised.id.split("-")[1]

    with depot.transaction() as connection:
        found = reservations.require_reservation(connection, number)
        missing = reservations.find_reservation(connection, "rsv-999999")

    assert found.id == promised.id
    assert missing is None


def test_an_unknown_reference_is_refused(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection, pytest.raises(NotFoundError) as raised:
        reservations.require_reservation(connection, "rsv-000404")

    assert raised.value.code == "reservation.not_found"


def test_the_list_shows_what_still_stands_soonest_first(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    late = _promise(depot, clock, supervisor, party="BORE", quantity=5, pickup_in_days=9)
    soon = _promise(depot, clock, supervisor, quantity=5, pickup_in_days=1)

    with depot.transaction() as connection:
        standing = reservations.list_reservations(connection, as_of=TODAY)
        everything = reservations.list_reservations(connection, as_of=TODAY, include_closed=True)

    assert [item.id for item in standing] == [soon.id, late.id]
    assert len(everything) == 2


def test_a_quantity_of_zero_is_refused(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with pytest.raises(InputError) as raised:
        _promise(depot, clock, supervisor, quantity=0)

    assert raised.value.code == "input.invalid_quantity"


def test_the_words_a_person_reads_come_from_the_ledger(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    promised = _promise(depot, clock, supervisor, pickup_in_days=4)

    with depot.transaction() as connection:
        described = reservations.describe(connection, promised, as_of=TODAY)

    assert described["party_code"] == "ACME"
    assert described["type_code"] == "CRATE"
    assert described["days_to_pickup"] == 4


def test_a_promise_past_its_pickup_day_wants_a_person(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _promise(depot, clock, supervisor, quantity=5, pickup_in_days=0)
    _promise(depot, clock, supervisor, party="BORE", quantity=5, pickup_in_days=4)

    found = overview.overview(depot.connection, as_of=TODAY)

    assert found.promises_due == 1
    assert "reservations list" in " ".join(found.attention)


def test_a_promise_that_lapsed_is_no_longer_due(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    promised = _promise(depot, clock, supervisor, quantity=5, pickup_in_days=0)
    clock.advance(60 * 60 * 24 * 2)

    with depot.transaction() as connection:
        reservation_closing.expire_due(connection, clock, actor=supervisor)

    found = overview.overview(depot.connection, as_of=clock.now().date())

    assert found.promises_due == 0
    assert promised.id.startswith("rsv-")


def test_an_issue_keeps_the_promise_it_was_made_for(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    promised = _promise(depot, clock, supervisor, quantity=12, pickup_in_days=1)
    clock.advance(60 * 60 * 24)

    with depot.transaction() as connection:
        movement = issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=TODAY + timedelta(days=1),
            quantity=12,
            reservation_reference=promised.id,
        )
        kept = reservations.require_reservation(connection, promised.id)
        free = reservation_capacity.free_quantity(
            connection, type_id=promised_type(depot), as_of=TODAY
        )

    assert kept.status is ReservationStatus.FULFILLED
    assert kept.close_note == f"issued as {movement.id}"
    assert free == 48


def test_an_issue_for_another_quantity_is_refused_and_rolled_back(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    promised = _promise(depot, clock, supervisor, quantity=12, pickup_in_days=1)
    clock.advance(60 * 60 * 24)

    with pytest.raises(RuleViolation) as raised, depot.transaction() as connection:
        issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=TODAY + timedelta(days=1),
            quantity=10,
            reservation_reference=promised.id,
        )

    assert raised.value.code == "reservation.quantity_mismatch"
    with depot.transaction() as connection:
        assert reservations.require_reservation(connection, promised.id).status is (
            ReservationStatus.OPEN
        )


def test_an_issue_to_another_party_is_refused(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    promised = _promise(depot, clock, supervisor, quantity=12, pickup_in_days=1)
    clock.advance(60 * 60 * 24)

    with pytest.raises(RuleViolation) as raised, depot.transaction() as connection:
        issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="BORE",
            occurred_on=TODAY + timedelta(days=1),
            quantity=12,
            reservation_reference=promised.id,
        )

    assert raised.value.code == "reservation.other_party"


def test_the_month_says_which_promises_were_kept(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    kept = _promise(depot, clock, supervisor, quantity=10, pickup_in_days=1)
    _promise(depot, clock, supervisor, party="BORE", quantity=4, pickup_in_days=1)
    _promise(depot, clock, supervisor, quantity=2, pickup_in_days=6)
    clock.advance(60 * 60 * 24)

    with depot.transaction() as connection:
        movement = issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=TODAY + timedelta(days=1),
            quantity=10,
            reservation_reference=kept.id,
        )
        assert movement.id.startswith("mov-")
    clock.advance(60 * 60 * 24 * 3)

    with depot.transaction() as connection:
        reservation_closing.expire_due(connection, clock, actor=supervisor)

    rows = promise_outcomes.outcomes(
        depot.connection,
        period_start=TODAY + timedelta(days=1),
        period_end=TODAY + timedelta(days=1),
    )

    by_party = {row.party_code: row for row in rows}
    assert by_party["ACME"].kept == 10
    assert by_party["ACME"].broken == 0
    assert by_party["BORE"].broken == 4
    assert by_party["BORE"].kept_share == 0.0
    assert promise_outcomes.totals(rows).promised == 14


def test_a_promise_whose_day_has_not_come_is_neither_kept_nor_broken(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _promise(depot, clock, supervisor, quantity=5, pickup_in_days=10)

    rows = promise_outcomes.outcomes(
        depot.connection,
        period_start=TODAY,
        period_end=TODAY + timedelta(days=30),
    )

    assert rows[0].still_open == 5
    assert rows[0].kept_share == 0.0


def test_the_promises_read_by_pickup_day(
    depot: Database,
    clock: FixedClock,
    supervisor: Actor,
) -> None:
    _promise(depot, clock, supervisor, quantity=5, pickup_in_days=2)
    _promise(depot, clock, supervisor, party="BORE", quantity=3, pickup_in_days=2)

    days = promise_outcomes.by_day(
        depot.connection,
        period_start=TODAY,
        period_end=TODAY + timedelta(days=7),
    )

    assert [day.day for day in days] == [TODAY + timedelta(days=2)]
    assert days[0].promised == 8
    assert days[0].still_open == 8
    assert days[0].kept_share == 0.0
