"""Deposit money that moved, and what it says about the balance owed."""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import movements, settlements
from tarekeep.domain.container_types import create_type
from tarekeep.domain.parties import create_party, require_party
from tarekeep.errors import InputError, RuleViolation
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor, Settlement
from tarekeep.store import Database

TODAY = date(2026, 12, 27)


@pytest.fixture
def depot(database: Database, clock: FixedClock, supervisor: Actor) -> Database:
    """One customer holding ten crates at 5.00, so 50.00 of deposit is owed back."""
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
        create_party(
            connection,
            clock,
            actor=supervisor,
            code="ACME",
            name="Acme Bakeries",
            role=PartyRole.CUSTOMER,
        )
        movements.intake(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            occurred_on=date(2026, 12, 1),
            quantity=50,
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 12, 2),
            quantity=10,
        )
    return database


def _settle(
    depot: Database,
    clock: FixedClock,
    actor: Actor,
    *,
    kind: str = settlements.COLLECTED,
    cents: int = 5000,
    on: date = TODAY,
) -> Settlement:
    with depot.transaction() as connection:
        return settlements.record(
            connection,
            clock,
            actor=actor,
            party_reference="ACME",
            kind=kind,
            amount_cents=cents,
            note="Advance against stock still out" if kind == settlements.REFUNDED else None,
            occurred_on=on,
        )


def test_collecting_a_deposit_is_written_down(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    written = _settle(depot, clock, supervisor)

    assert written.id.startswith("stl-")
    assert written.kind == settlements.COLLECTED
    assert settlements.cash_held(depot.connection, party_id=written.party_id) == 5000


def test_the_position_compares_cash_held_with_what_is_owed(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    written = _settle(depot, clock, supervisor)

    found = settlements.position(depot.connection, party_id=written.party_id)

    assert found.collected_cents == 5000
    assert found.liability_cents == 5000
    assert found.held_cents == 5000
    assert found.difference_cents == 0


def test_handing_deposit_back_reduces_what_is_held(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _settle(depot, clock, supervisor, cents=5000)
    _settle(depot, clock, supervisor, kind=settlements.REFUNDED, cents=2000)

    held = settlements.cash_held(depot.connection, party_id=party_id(depot))

    assert held == 3000


def party_id(depot: Database) -> str:
    return str(
        depot.connection.execute("SELECT id FROM parties WHERE code = 'ACME'").fetchone()["id"]
    )


def test_a_refund_beyond_what_is_held_is_refused(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _settle(depot, clock, supervisor, cents=1000)

    with pytest.raises(RuleViolation) as raised:
        _settle(depot, clock, supervisor, kind=settlements.REFUNDED, cents=1500)

    assert raised.value.code == "settlement.refund_exceeds_held"
    assert raised.value.details["held_cents"] == 1000


def test_a_zero_settlement_is_refused(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with pytest.raises(InputError):
        _settle(depot, clock, supervisor, cents=0)


def test_an_unknown_kind_is_refused(depot: Database, clock: FixedClock, supervisor: Actor) -> None:
    with pytest.raises(InputError) as raised:
        _settle(depot, clock, supervisor, kind="forgiven")

    assert raised.value.code == "input.invalid_kind"


def test_a_settlement_dated_in_a_closed_month_is_refused(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        connection.execute(
            """
            INSERT INTO closed_periods (id, period_start, period_end, closed_at, closed_by)
            VALUES ('pdc-000001', '2026-11-01', '2026-11-30', '2026-12-01T00:00:00+00:00', ?)
            """,
            (supervisor.id,),
        )

    with pytest.raises(RuleViolation) as raised:
        _settle(depot, clock, supervisor, on=date(2026, 11, 20))

    assert raised.value.code == "period.closed"


def test_the_period_totals_add_up_per_party(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _settle(depot, clock, supervisor, cents=5000)
    _settle(depot, clock, supervisor, kind=settlements.REFUNDED, cents=1000)

    totals = settlements.period_totals(
        depot.connection, period_start=date(2026, 12, 1), period_end=date(2026, 12, 31)
    )

    assert totals == [("ACME", party_id(depot), 5000, 1000)]


def test_the_list_reads_oldest_first_and_can_be_narrowed(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _settle(depot, clock, supervisor, cents=5000, on=date(2026, 12, 5))
    _settle(depot, clock, supervisor, kind=settlements.REFUNDED, cents=1000, on=date(2026, 12, 20))

    with depot.transaction() as connection:
        everything = settlements.settlements(connection, party_id=party_id(depot))
        window = settlements.settlements(
            connection,
            party_id=party_id(depot),
            period_start=date(2026, 12, 10),
            period_end=date(2026, 12, 31),
        )

    assert [item.kind for item in everything] == [settlements.COLLECTED, settlements.REFUNDED]
    assert [item.kind for item in window] == [settlements.REFUNDED]


def test_the_refund_guard_and_the_position_are_the_same_number(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """What the guard refuses against is what the month-end report shows."""
    with database.transaction() as connection:
        create_party(
            connection,
            clock,
            actor=supervisor,
            code="ACME",
            name="Acme",
            role=PartyRole.CUSTOMER,
        )
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind="collected",
            amount_cents=10000,
            occurred_on=date(2026, 1, 5),
        )
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind="refunded",
            amount_cents=3000,
            occurred_on=date(2026, 1, 6),
        )
        party_id = require_party(connection, "ACME").id
        held = settlements.cash_held(connection, party_id=party_id)
        found = settlements.position(connection, party_id=party_id)
        with pytest.raises(RuleViolation) as caught:
            settlements.record(
                connection,
                clock,
                actor=supervisor,
                party_reference="ACME",
                kind="refunded",
                amount_cents=8000,
                occurred_on=date(2026, 1, 7),
            )
    assert held == found.held_cents == 7000
    assert caught.value.details["held_cents"] == held
