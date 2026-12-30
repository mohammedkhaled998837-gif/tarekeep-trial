"""Deposits agreed with one party, and what the issue charges."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import movements, party_rates, statements
from tarekeep.domain.container_types import create_type
from tarekeep.domain.parties import create_party
from tarekeep.errors import InputError, RuleViolation
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor, PartyRate
from tarekeep.store import Database

TODAY = date(2026, 12, 27)


@pytest.fixture
def depot(database: Database, clock: FixedClock, supervisor: Actor) -> Database:
    """One pooled crate type at 5.00, one customer."""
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
        create_party(
            connection,
            clock,
            actor=supervisor,
            code="BORE",
            name="Borealis Foods",
            role=PartyRole.CUSTOMER,
        )
        movements.intake(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            occurred_on=date(2026, 12, 20),
            quantity=100,
        )
    return database


def _agree(
    depot: Database,
    clock: FixedClock,
    actor: Actor,
    *,
    party: str = "ACME",
    cents: int = 650,
    effective_from: date = date(2026, 12, 1),
) -> PartyRate:
    with depot.transaction() as connection:
        return party_rates.set_rate(
            connection,
            clock,
            actor=actor,
            party_reference=party,
            type_reference="CRATE",
            deposit_cents=cents,
            effective_from=effective_from,
        )


def test_an_agreed_rate_is_recorded_for_one_party_and_type(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    agreed = _agree(depot, clock, supervisor)

    assert agreed.id.startswith("prt-")
    assert agreed.deposit_cents == 650


def test_the_issue_charges_the_agreed_price(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _agree(depot, clock, supervisor)

    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=TODAY,
            quantity=10,
        )
        charged = connection.execute(
            "SELECT rate_cents, quantity_issued FROM deposit_holdings ORDER BY rowid DESC LIMIT 1"
        ).fetchone()

    assert charged["rate_cents"] == 650
    assert charged["quantity_issued"] == 10


def test_a_party_without_an_agreement_pays_the_type_rate(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _agree(depot, clock, supervisor)

    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="BORE",
            occurred_on=TODAY,
            quantity=1,
        )
        charged = connection.execute(
            "SELECT rate_cents FROM deposit_holdings ORDER BY rowid DESC LIMIT 1"
        ).fetchone()

    assert charged["rate_cents"] == 500


def test_an_agreement_does_not_reach_back_before_it_started(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _agree(depot, clock, supervisor, effective_from=date(2026, 12, 20))

    with depot.transaction() as connection:
        before = party_rates.charge_cents(
            connection,
            party_id=party_id(depot, "ACME"),
            type_id=type_id(depot),
            on=date(2026, 12, 10),
        )
        after = party_rates.charge_cents(
            connection,
            party_id=party_id(depot, "ACME"),
            type_id=type_id(depot),
            on=date(2026, 12, 21),
        )

    assert before == 500
    assert after == 650


def type_id(depot: Database) -> str:
    return str(
        depot.connection.execute("SELECT id FROM container_types WHERE code = 'CRATE'").fetchone()[
            "id"
        ]
    )


def party_id(depot: Database, code: str) -> str:
    return str(
        depot.connection.execute("SELECT id FROM parties WHERE code = ?", (code,)).fetchone()["id"]
    )


def test_a_later_agreement_replaces_the_price_from_its_own_day(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _agree(depot, clock, supervisor, cents=650, effective_from=date(2026, 12, 1))
    _agree(depot, clock, supervisor, cents=700, effective_from=date(2026, 12, 25))

    with depot.transaction() as connection:
        today = party_rates.charge_cents(
            connection, party_id=party_id(depot, "ACME"), type_id=type_id(depot), on=TODAY
        )
        earlier = party_rates.charge_cents(
            connection,
            party_id=party_id(depot, "ACME"),
            type_id=type_id(depot),
            on=date(2026, 12, 10),
        )

    assert today == 700
    assert earlier == 650


def test_the_agreements_are_append_only(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _agree(depot, clock, supervisor, effective_from=date(2026, 12, 20))

    with pytest.raises(RuleViolation) as raised:
        _agree(depot, clock, supervisor, cents=700, effective_from=date(2026, 12, 10))

    assert raised.value.code == "rate.not_append_only"


def test_an_agreement_dated_in_a_closed_month_is_refused(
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
        _agree(depot, clock, supervisor, effective_from=date(2026, 11, 15))

    assert raised.value.code == "period.closed"


def test_a_negative_agreement_is_refused(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with pytest.raises(InputError):
        _agree(depot, clock, supervisor, cents=-1)


def test_an_unknown_party_is_refused(depot: Database, clock: FixedClock, supervisor: Actor) -> None:
    with pytest.raises(InputError):
        _agree(depot, clock, supervisor, party="NOPE")


def test_the_agreements_read_back_oldest_first(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _agree(depot, clock, supervisor, cents=650, effective_from=date(2026, 12, 1))
    _agree(depot, clock, supervisor, cents=700, effective_from=date(2026, 12, 25))

    with depot.transaction() as connection:
        history = party_rates.rates_for(connection, party_id=party_id(depot, "ACME"))

    assert [item.deposit_cents for item in history] == [650, 700]
    assert history[-1].effective_from == TODAY - timedelta(days=2)


def test_the_statement_values_the_issue_at_the_agreed_price(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _agree(depot, clock, supervisor, cents=650, effective_from=date(2026, 12, 1))

    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=TODAY,
            quantity=10,
        )
        issued = statements.generate(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            period_start=date(2026, 12, 1),
            period_end=date(2026, 12, 31),
        )

    assert issued.issued_value_cents == 6500
    assert issued.closing_value_cents == 6500
