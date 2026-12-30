"""The overview: one screen of readings, and the ones that want a person."""

from __future__ import annotations

import json
from datetime import date

import pytest

from tarekeep.cli.main import entrypoint
from tarekeep.clock import FixedClock
from tarekeep.domain import counts, movements, overview, periods, settlements
from tarekeep.domain.container_types import create_type
from tarekeep.domain.containers import register
from tarekeep.domain.parties import create_party
from tarekeep.domain.reconciliation import reconcile
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database

JANUARY = date(2026, 1, 1)
AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


@pytest.fixture
def depot(database: Database, clock: FixedClock, supervisor: Actor) -> Database:
    """A keg issued in January and never returned."""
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
        register(
            connection,
            clock,
            actor=supervisor,
            serial="K-1",
            type_reference="KEG50",
            acquired_on=JANUARY,
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 5),
            serials=("K-1",),
        )
    return database


def test_a_quiet_ledger_asks_for_nothing(depot: Database) -> None:
    found = overview.overview(depot.connection, as_of=date(2026, 1, 20))
    assert found.exposure_cents == 3000
    assert found.containers == {"issued": 1}
    assert found.aged_quantity == 0
    assert found.attention == ()


def test_a_holding_past_the_window_is_named(depot: Database) -> None:
    found = overview.overview(depot.connection, as_of=date(2026, 12, 27))
    assert found.aged_quantity == 1
    assert found.aged_value_cents == 3000
    assert "reports aged-loss" in found.attention[0]


def test_an_open_count_and_a_late_change_both_speak(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        connection.execute(
            "INSERT INTO count_sessions (id, status, opened_at, opened_by) "
            "VALUES ('cnt-000001', 'open', '2026-01-10T00:00:00+00:00', ?)",
            (supervisor.id,),
        )
        closed = periods.close(
            connection, clock, actor=supervisor, period_start=JANUARY, period_end=date(2026, 1, 31)
        )
        periods.reopen(
            connection, clock, actor=supervisor, period_reference=closed.id, reason="late docket"
        )
    clock.advance(3600)
    with depot.transaction() as connection:
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 20),
            serials=("K-1",),
        )
    found = overview.overview(depot.connection, as_of=date(2026, 1, 25))
    assert found.open_counts == 1
    assert found.late_changes == 1
    assert found.closed_periods == 0, "the close was lifted, so nothing is closed now"
    text = " ".join(found.attention)
    assert "count session" in text
    assert "periods changes" in text


def test_the_command_prints_the_screen(depot: Database, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        entrypoint(
            ["--db", str(depot.path), "--at", AT, "reports", "overview", "--as-of", "2026-01-20"]
        )
        == 0
    )
    output = capsys.readouterr().out
    assert "deposit value      30.00" in output
    assert "containers         1 (issued 1)" in output
    assert "nothing needs attention" in output


def test_the_command_has_a_json_payload(
    depot: Database, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        entrypoint(
            [
                "--db",
                str(depot.path),
                "--at",
                AT,
                "--json",
                "reports",
                "overview",
                "--as-of",
                "2026-12-27",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["exposure_cents"] == 3000
    assert payload["aged_quantity"] == 1
    assert payload["attention"]


def test_the_open_count_number_comes_from_the_count_module(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """One number, one home: the overview counts what the count module calls open."""
    with depot.transaction() as connection:
        connection.execute(
            "INSERT INTO count_sessions (id, status, opened_at, opened_by) "
            "VALUES ('cnt-000001', 'open', '2026-01-10T00:00:00+00:00', ?)",
            (supervisor.id,),
        )
    with depot.transaction() as connection:
        found = overview.overview(connection, as_of=date(2026, 1, 25))
        listed = counts.open_sessions(connection)
    assert found.open_counts == len(listed) == 1


def test_the_closed_period_number_comes_from_the_period_module(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        periods.close(
            connection, clock, actor=supervisor, period_start=JANUARY, period_end=date(2026, 1, 31)
        )
    with depot.transaction() as connection:
        found = overview.overview(connection, as_of=date(2026, 1, 25))
        listed = periods.listing(connection, include_open=False)
    assert found.closed_periods == len(listed) == 1


def test_the_screen_carries_the_gap_between_cash_and_deposit(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A reading on the screen, from the report that owns it.

    It is not an attention line: a depot that records deposits as a balance and not as
    cash would be told every morning that the two halves differ.
    """
    with depot.transaction() as connection:
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind="collected",
            amount_cents=1000,
            occurred_on=date(2026, 1, 5),
        )
    with depot.transaction() as connection:
        found = overview.overview(connection, as_of=date(2026, 1, 25))
        book = reconcile(connection)
    assert found.reconciliation_difference_cents == book.difference_cents == 1000 - 3000
    assert found.reconciliation_parties_out == book.parties_out == 1
    assert all("reconciliation" not in item for item in found.attention)


def test_the_overview_says_what_is_waiting_to_go_back(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The morning question includes "is any of this money somebody else's?"."""
    with depot.transaction() as connection:
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=9000,
            occurred_on=date(2026, 12, 20),
        )

    found = overview.overview(depot.connection, as_of=date(2026, 12, 27))

    assert found.refundable_cents == 6000
    assert found.money_leaving is True
    assert any("refundable" in item for item in found.attention)
    assert found.payload()["refundable_cents"] == 6000


def test_a_quiet_morning_does_not_mention_money_going_back(depot: Database) -> None:
    found = overview.overview(depot.connection, as_of=date(2026, 12, 27))

    assert found.refundable_cents == 0
    assert found.money_leaving is False
    assert not any("refundable" in item for item in found.attention)
