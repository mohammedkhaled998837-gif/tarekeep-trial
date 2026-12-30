"""The day book: entered today against dated today."""

from __future__ import annotations

import json
from datetime import date

import pytest

from tarekeep.cli.main import entrypoint
from tarekeep.clock import FixedClock
from tarekeep.domain import daybook, movement_reversal, movements, settlements
from tarekeep.domain.container_types import create_type
from tarekeep.domain.parties import create_party, set_deposit_limit
from tarekeep.domain.payout_runs import pay_out
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


@pytest.fixture
def traffic(database: Database, clock: FixedClock, supervisor: Actor) -> Database:
    """Two pallets in on the 3rd, four out to a customer dated the 5th."""
    with database.transaction() as connection:
        create_type(
            connection,
            clock,
            actor=supervisor,
            code="PAL",
            name="Pallet",
            tracking=Tracking.POOLED,
            deposit_cents=500,
            effective_from=date(2026, 1, 1),
        )
        create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        movements.intake(
            connection,
            clock,
            actor=supervisor,
            type_reference="PAL",
            occurred_on=date(2026, 1, 3),
            quantity=10,
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="PAL",
            party_reference="ACME",
            occurred_on=date(2026, 1, 5),
            quantity=4,
        )
    return database


def test_both_lists_hold_what_was_entered_and_what_was_dated(
    traffic: Database, clock: FixedClock
) -> None:
    """Both entries were typed on the same day, but they happened on two days."""
    recorded_day = clock.now().date()
    entered = daybook.day_book(traffic.connection, day=recorded_day)
    assert [entry.movement_id for entry in entered.entered] == ["mov-000001", "mov-000002"]
    assert entered.entered_quantity == 14
    assert entered.dated == (), "nothing happened on the day they were entered"
    dated = daybook.day_book(traffic.connection, day=date(2026, 1, 5))
    assert [entry.movement_id for entry in dated.dated] == ["mov-000002"]
    assert dated.dated_quantity == 4
    assert dated.entered == ()


def test_an_entry_carries_who_signed_it(traffic: Database) -> None:
    found = daybook.day_book(traffic.connection, day=date(2026, 1, 5))
    entry = found.dated[0]
    assert entry.actor_name == SIGNER
    assert entry.to_party == "ACME"
    assert entry.type_code == "PAL"


def test_the_day_command_prints_both_lists(
    traffic: Database, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        entrypoint(["--db", str(traffic.path), "--at", AT, "reports", "day", "--on", "2026-01-05"])
        == 0
    )
    output = capsys.readouterr().out
    assert "day         2026-01-05" in output
    assert "entered today (0 containers)" in output
    assert "dated today (4 containers)" in output
    assert "mov-000002" in output


def test_the_day_command_has_a_json_payload(
    traffic: Database, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        entrypoint(
            [
                "--db",
                str(traffic.path),
                "--at",
                AT,
                "--json",
                "reports",
                "day",
                "--on",
                "2026-01-05",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["day"] == "2026-01-05"
    assert payload["dated"][0]["movement_id"] == "mov-000002"
    assert payload["dated_quantity"] == 4


def test_the_day_book_carries_the_deposit_cash_of_the_day(
    traffic: Database, clock: FixedClock, supervisor: Actor, capsys: pytest.CaptureFixture[str]
) -> None:
    """The containers and the money are one day's work, on one page.

    A cashier closing up wants both: what moved, and what came in or went back over
    the counter. The page was movement-only, and the cash lived in another report.
    """
    with traffic.transaction() as connection:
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
            occurred_on=date(2026, 1, 5),
        )
    with traffic.transaction() as connection:
        found = daybook.day_book(connection, day=date(2026, 1, 5))
    # The two settlements were entered today and dated to the 5th, so they show on
    # the dated side and the entered side belongs to the day they were written.
    assert [entry.kind for entry in found.cash_dated] == ["collected", "refunded"]
    assert found.cash_dated_cents == 7000
    assert found.cash_entered == ()
    assert found.cash_entered_cents == 0

    assert (
        entrypoint(
            [
                "--db",
                str(traffic.path),
                "--at",
                AT,
                "reports",
                "day",
                "--on",
                "2026-01-05",
            ]
        )
        == 0
    )
    printed = capsys.readouterr().out
    assert "cash dated today (70.00, 2 settlement(s))" in printed


def test_the_day_book_separates_a_correction_from_new_money(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A cashier closing up has to see that one of the day's entries cancels another."""
    with depot.transaction() as connection:
        wrong = settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=3000,
            occurred_on=date(2026, 12, 27),
        )
        settlements.reverse(
            connection,
            clock,
            actor=supervisor,
            settlement_id=wrong.id,
            reason="typed 30.00 instead of 3.00",
        )

    book = daybook.day_book(depot.connection, day=date(2026, 12, 27))
    assert book.corrections_cents == 3000
    assert [entry.is_correction for entry in book.cash_dated] == [False, True]


def test_a_correction_entered_today_sits_apart_from_the_traffic(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A day of fixing entries is not a day of business, so it is counted on its own."""
    with depot.transaction() as connection:
        original = movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 12, 2),
            quantity=10,
        )
    with depot.transaction() as connection:
        movement_reversal.reverse(
            connection, clock, actor=supervisor, movement_id=original.id, reason="wrong party"
        )

    found = daybook.day_book(depot.connection, day=date(2026, 12, 27))

    assert len(found.corrections) == 1
    assert found.corrected_quantity == 10
    assert found.corrections[0].movement_id != original.id


def test_a_day_with_no_corrections_has_none(depot: Database) -> None:
    found = daybook.day_book(depot.connection, day=date(2026, 12, 27))

    assert found.corrections == ()
    assert found.corrected_quantity == 0


def test_a_handover_says_whether_anything_happened(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The first line of a handover is whether there is anything to hand over."""
    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 12, 27),
            quantity=5,
        )

    found = daybook.handover(depot.connection, day=date(2026, 12, 27))

    assert found.quiet is True
    assert found.book.entered_quantity == 105
    assert found.payload()["day"] == "2026-12-27"


def test_a_handover_counts_the_caps_set_aside_and_the_refunds_paid(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=1000,
            effective_from=date(2026, 12, 1),
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 12, 27),
            quantity=5,
            over_cap="owner approved",
        )
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=9000,
            occurred_on=date(2026, 12, 27),
        )
    with depot.transaction() as connection:
        pay_out(connection, clock, actor=supervisor, on=date(2026, 12, 27))

    found = daybook.handover(depot.connection, day=date(2026, 12, 27))

    assert found.overrides == 1
    assert found.payouts == 1
    assert found.payout_cents == 6500
    assert found.refundable_cents == 0


def test_a_quiet_day_says_so(depot: Database) -> None:
    found = daybook.handover(depot.connection, day=date(2026, 12, 20))

    assert found.quiet is False
    assert found.payload()["quiet"] is False
