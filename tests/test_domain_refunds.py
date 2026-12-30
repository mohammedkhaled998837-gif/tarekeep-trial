"""The payout list: who is owed money back, how much, and since when.

The refundable amount is arithmetic; the date is the part a balance cannot answer, so
these tests are mostly about which payment is still open after a refund has gone out.
"""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import movements, settlements
from tarekeep.domain.container_types import create_type
from tarekeep.domain.parties import create_party
from tarekeep.domain.refunds import refunds
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database


@pytest.fixture
def depot(database: Database, clock: FixedClock, supervisor: Actor) -> Database:
    """ACME paid 80.00 and holds 50.00 of deposit; BORE paid 15.00 and holds nothing."""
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
        for code in ("ACME", "BORE", "DELT"):
            create_party(
                connection,
                clock,
                actor=supervisor,
                code=code,
                name=code.title(),
                role=PartyRole.CUSTOMER,
            )
        movements.intake(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            quantity=100,
            occurred_on=date(2026, 11, 1),
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 2),
            quantity=10,
        )
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=8000,
            occurred_on=date(2026, 11, 3),
        )
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="BORE",
            kind=settlements.COLLECTED,
            amount_cents=1500,
            occurred_on=date(2026, 11, 4),
        )
    return database


def test_every_party_ahead_on_cash_is_listed_and_no_other(depot: Database) -> None:
    """ACME is 30.00 ahead, BORE paid for stock it never took, DELT has no money at all."""
    payout = refunds(depot.connection, on=date(2026, 12, 20))

    assert [line.party_code for line in payout.lines] == ["ACME", "BORE"]
    assert payout.lines[0].refundable_cents == 3000
    assert payout.lines[1].refundable_cents == 1500
    assert payout.total_cents == 4500


def test_the_list_is_read_on_the_day_it_is_asked_about(depot: Database) -> None:
    """On the third of November BORE had not paid yet, so only ACME's money is ahead."""
    payout = refunds(depot.connection, on=date(2026, 11, 3))

    assert [line.party_code for line in payout.lines] == ["ACME"]
    assert payout.total_cents == 3000


def test_the_date_is_the_oldest_payment_still_open(depot: Database) -> None:
    payout = refunds(depot.connection, on=date(2026, 12, 20))

    assert payout.lines[0].since == date(2026, 11, 3)
    assert payout.lines[0].age_days(date(2026, 12, 20)) == 47


def test_a_refund_moves_the_oldest_payment_out_of_the_queue(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A second payment, then a refund that clears the first: the queue starts at the second."""
    with depot.transaction() as connection:
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="BORE",
            kind=settlements.COLLECTED,
            amount_cents=500,
            occurred_on=date(2026, 11, 15),
        )
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="BORE",
            kind=settlements.REFUNDED,
            amount_cents=1500,
            occurred_on=date(2026, 11, 20),
        )

    payout = refunds(depot.connection, on=date(2026, 12, 20))
    bore = next(line for line in payout.lines if line.party_code == "BORE")

    assert bore.refundable_cents == 500
    assert bore.since == date(2026, 11, 15)


def test_the_threshold_hides_the_small_ones(depot: Database) -> None:
    kept = refunds(depot.connection, on=date(2026, 12, 20), min_cents=2000)

    assert [line.party_code for line in kept.lines] == ["ACME"]
    assert refunds(depot.connection, on=date(2026, 12, 20), min_cents=3001).lines == ()


def test_a_party_with_no_money_and_no_stock_is_not_on_the_list(depot: Database) -> None:
    payout = refunds(depot.connection, on=date(2026, 12, 20))

    assert all(line.party_code != "DELT" for line in payout.lines)


def test_the_payout_list_can_be_read_for_one_party(depot: Database) -> None:
    payout = refunds(depot.connection, on=date(2026, 12, 20), party_id=_party(depot, "BORE"))

    assert [line.party_code for line in payout.lines] == ["BORE"]
    assert payout.total_cents == 1500


def _party(database: Database, code: str) -> str:
    row = database.connection.execute("SELECT id FROM parties WHERE code = ?", (code,)).fetchone()
    return str(row["id"])
