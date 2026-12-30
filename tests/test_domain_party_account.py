"""The party account page: opening, what moved, what was paid, and what is open.

The page is an argument, so the numbers on it have to be the ones the ledger already
answers with: the opening balance the statements use, the buckets the statement lines
use, and the exposure the lots show. Each test builds one period and reads the same
number two ways.
"""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import movement_reversal, movements, party_account, settlements
from tarekeep.domain.container_types import create_type
from tarekeep.domain.holding_queries import exposure_cents, liability_as_of
from tarekeep.domain.parties import create_party, set_deposit_limit
from tarekeep.domain.payout_runs import pay_out
from tarekeep.domain.statements import generate
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database

JANUARY = date(2026, 1, 1)
NOVEMBER = date(2026, 11, 1)
DECEMBER = date(2026, 12, 1)


@pytest.fixture
def depot(database: Database, clock: FixedClock, supervisor: Actor) -> Database:
    """One pooled crate at 5.00, two customers, a hundred crates on site."""
    with database.transaction() as connection:
        create_type(
            connection,
            clock,
            actor=supervisor,
            code="CRATE",
            name="Bakery crate",
            tracking=Tracking.POOLED,
            deposit_cents=500,
            effective_from=JANUARY,
        )
        for code in ("ACME", "BORE"):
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
            occurred_on=NOVEMBER,
            quantity=100,
        )
    return database


def party_id(depot: Database, code: str) -> str:
    row = depot.connection.execute("SELECT id FROM parties WHERE code = ?", (code,)).fetchone()
    return str(row["id"])


def page(depot: Database, code: str, start: date, end: date) -> party_account.PartyAccount:
    return party_account.build(
        depot.connection,
        party_id=party_id(depot, code),
        code=code,
        period_start=start,
        period_end=end,
    )


def test_an_issue_in_the_period_is_the_closing_balance(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 4),
            quantity=6,
        )

    account = page(depot, "ACME", NOVEMBER, date(2026, 11, 30))

    assert account.opening_value_cents == 0
    assert account.issued_cents == 3000
    assert account.containers_in == 6
    assert account.closing_value_cents == 3000


def test_the_opening_balance_is_what_happened_before_the_period(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 4),
            quantity=6,
        )

    december = page(depot, "ACME", DECEMBER, date(2026, 12, 31))

    assert december.opening_value_cents == 3000
    assert december.issued_cents == 0
    assert december.closing_value_cents == 3000


def test_a_transfer_in_is_a_containers_in_line_and_a_deposit(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The receiver's page shows the stock and the deposit the transfer carried."""
    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 4),
            quantity=6,
        )
        movements.hand_over(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            from_reference="ACME",
            to_reference="BORE",
            occurred_on=date(2026, 11, 10),
            quantity=2,
        )

    bore = page(depot, "BORE", NOVEMBER, date(2026, 11, 30))
    acme = page(depot, "ACME", NOVEMBER, date(2026, 11, 30))

    assert bore.containers_in == 2
    assert bore.closing_value_cents == 1000
    assert acme.containers_out == 2
    assert acme.closing_value_cents == 2000
    assert acme.closing_value_cents + bore.closing_value_cents == 3000


def test_the_page_counts_the_cash_the_corrections_and_the_statements(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 4),
            quantity=6,
        )
        wrong = settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=3000,
            occurred_on=date(2026, 11, 5),
        )
        settlements.reverse(
            connection, clock, actor=supervisor, settlement_id=wrong.id, reason="wrong party"
        )
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=3000,
            occurred_on=date(2026, 11, 6),
        )
        generate(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            period_start=NOVEMBER,
            period_end=date(2026, 11, 30),
        )

    account = page(depot, "ACME", NOVEMBER, date(2026, 11, 30))

    assert account.cash_collected_cents == 6000
    assert account.cash_refunded_cents == 3000
    assert account.corrections_cents == 3000
    assert account.held_cents == 3000
    assert len(account.statements) == 1
    assert account.statements[0].closing_value_cents == account.closing_value_cents


def test_a_page_ending_today_has_to_match_the_lots(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The page adds up movements; the exposure counts lots. Same deposit, same number."""
    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 4),
            quantity=6,
        )
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 12),
            quantity=1,
        )

    account = page(depot, "ACME", NOVEMBER, date(2026, 12, 27))
    owed = exposure_cents(depot.connection, party_id=party_id(depot, "ACME"))

    assert account.closing_value_cents == owed == 2500
    assert party_account.closing_matches_the_lots(account, owed, today=date(2026, 12, 27))


def test_a_past_page_is_not_asked_to_match_the_lots_today(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The lots have moved since a past period ended, so the question is not asked."""
    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 4),
            quantity=6,
        )
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 12, 2),
            quantity=6,
        )

    november = page(depot, "ACME", NOVEMBER, date(2026, 11, 30))
    owed = exposure_cents(depot.connection, party_id=party_id(depot, "ACME"))

    assert november.closing_value_cents == 3000
    assert owed == 0
    assert party_account.closing_matches_the_lots(november, owed, today=date(2026, 12, 27))


def test_the_liability_on_a_past_day_ignores_what_happened_after_it(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The per-date reading is the one an auditor asks for, and it is not today's."""
    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 4),
            quantity=6,
        )
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 12, 2),
            quantity=6,
        )
        acme = party_id(depot, "ACME")
        crate = str(
            depot.connection.execute(
                "SELECT id FROM container_types WHERE code = 'CRATE'"
            ).fetchone()["id"]
        )
        before = liability_as_of(depot.connection, on=date(2026, 12, 1))
        after = liability_as_of(depot.connection, on=date(2026, 12, 2))

    assert before[(acme, crate)] == (6, 3000)
    assert after.get((acme, crate), (0, 0)) == (0, 0)


def test_the_liability_today_is_the_exposure(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 4),
            quantity=6,
        )
        movements.hand_over(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            from_reference="ACME",
            to_reference="BORE",
            occurred_on=date(2026, 11, 10),
            quantity=2,
        )

    today = liability_as_of(depot.connection, on=date(2026, 12, 27))
    total = sum(value for _, value in today.values())

    assert total == exposure_cents(depot.connection)


def test_the_account_page_says_what_is_refundable_and_what_a_run_paid(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The page a dispute is argued from has to carry "we already sent it back"."""
    with depot.transaction() as connection:
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=8000,
            occurred_on=date(2026, 11, 5),
        )
    with depot.transaction() as connection:
        run = pay_out(connection, clock, actor=supervisor, on=date(2026, 11, 20))

    page = party_account.build(
        depot.connection,
        party_id=party_id(depot, "ACME"),
        code="ACME",
        period_start=date(2026, 11, 1),
        period_end=date(2026, 11, 30),
    )

    assert [run_id for run_id, _, _ in page.payouts] == [run.id]
    assert page.payouts[0][2] == 8000
    assert page.refundable_cents == 0
    payload = page.payload()
    assert payload["refundable_cents"] == 0


def test_a_party_with_nothing_paid_back_has_no_runs_on_the_page(depot: Database) -> None:
    page = party_account.build(
        depot.connection,
        party_id=party_id(depot, "ACME"),
        code="ACME",
        period_start=date(2026, 11, 1),
        period_end=date(2026, 11, 30),
    )

    assert page.payouts == ()
    assert page.refundable_cents == 0


def test_the_account_page_names_the_movements_it_corrected(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """ "You charged me for something we never took" is sometimes answered by "already fixed"."""
    with depot.transaction() as connection:
        original = movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 4),
            quantity=6,
        )
    with depot.transaction() as connection:
        reversal = movement_reversal.reverse(
            connection,
            clock,
            actor=supervisor,
            movement_id=original.id,
            reason="wrong party",
            on=date(2026, 11, 20),
        )

    page = party_account.build(
        depot.connection,
        party_id=party_id(depot, "ACME"),
        code="ACME",
        period_start=NOVEMBER,
        period_end=date(2026, 11, 30),
    )

    assert [row[0] for row in page.corrections] == [reversal.id]
    assert page.corrections[0][1] == original.id
    assert page.corrections[0][3] == 6
    payload = page.payload()
    assert payload["corrections"] == page.payload()["corrections"]
    assert payload["overrides"] == 0


def test_the_account_page_counts_the_caps_it_was_let_past(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=1000,
            effective_from=date(2026, 11, 1),
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 4),
            quantity=6,
            over_cap="owner approved",
        )

    page = party_account.build(
        depot.connection,
        party_id=party_id(depot, "ACME"),
        code="ACME",
        period_start=NOVEMBER,
        period_end=date(2026, 11, 30),
    )

    assert page.overrides == 1
    assert page.payload()["overrides"] == 1
