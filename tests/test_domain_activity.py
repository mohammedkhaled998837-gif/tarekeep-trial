"""Activity: what moved over a period, and who moved it."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint
from tarekeep.clock import FixedClock
from tarekeep.domain import activity, movement_reversal, movements, settlements
from tarekeep.domain.container_types import create_type
from tarekeep.domain.containers import register
from tarekeep.domain.parties import create_party
from tarekeep.errors import InputError
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor, Party
from tarekeep.store import Database

JANUARY = date(2026, 1, 1)
AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


@pytest.fixture
def traffic(database: Database, clock: FixedClock, supervisor: Actor) -> Party:
    """Two pallets in on 3 January, then one keg out on the 5th and back on the 12th."""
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
        customer = create_party(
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
        register(
            connection,
            clock,
            actor=supervisor,
            serial="K-2",
            type_reference="KEG50",
            acquired_on=JANUARY,
        )
        create_type(
            connection,
            clock,
            actor=supervisor,
            code="PAL",
            name="Pallet",
            tracking=Tracking.POOLED,
            deposit_cents=500,
            effective_from=JANUARY,
        )
        movements.intake(
            connection,
            clock,
            actor=supervisor,
            type_reference="PAL",
            occurred_on=date(2026, 1, 3),
            quantity=2,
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
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 12),
            serials=("K-1",),
        )
    return customer


def test_period_with_nothing_in_it_is_empty(database: Database) -> None:
    found = activity.activity(database.connection, since=date(2026, 5, 1), until=date(2026, 5, 31))
    assert found.movements == 0
    assert found.quantity == 0
    assert found.by_day == ()
    assert found.by_actor == ()
    assert found.by_kind == {}


def test_a_reversed_period_is_refused(database: Database) -> None:
    with pytest.raises(InputError) as caught:
        activity.activity(database.connection, since=date(2026, 2, 1), until=date(2026, 1, 31))
    assert caught.value.code == "report.period_out_of_order"
    assert caught.value.details["since"] == "2026-02-01"


def test_traffic_is_cut_by_day_actor_and_kind(database: Database, traffic: Party) -> None:
    found = activity.activity(database.connection, since=JANUARY, until=date(2026, 1, 31))
    assert found.movements == 3
    assert found.quantity == 4
    assert [day.day for day in found.by_day] == [
        date(2026, 1, 3),
        date(2026, 1, 5),
        date(2026, 1, 12),
    ]
    assert [day.quantity for day in found.by_day] == [2, 1, 1]
    assert [actor.actor_name for actor in found.by_actor] == [SIGNER]
    assert found.by_kind == {"intake": 1, "issue": 1, "return": 1}


def test_the_period_bounds_are_inclusive(database: Database, traffic: Party) -> None:
    found = activity.activity(database.connection, since=date(2026, 1, 5), until=date(2026, 1, 12))
    assert [day.day for day in found.by_day] == [date(2026, 1, 5), date(2026, 1, 12)]


def test_a_party_filter_keeps_only_that_party_s_sides(database: Database, traffic: Party) -> None:
    everything = activity.activity(database.connection, since=JANUARY, until=date(2026, 1, 31))
    one_party = activity.activity(
        database.connection,
        since=JANUARY,
        until=date(2026, 1, 31),
        party_id=traffic.id,
    )
    assert one_party.movements == 2
    assert one_party.quantity == 2
    assert one_party.quantity < everything.quantity


def test_activity_command_prints_the_period(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db_path = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db_path), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    capsys.readouterr()
    assert (
        entrypoint(
            [
                "--db",
                str(db_path),
                "--actor",
                SIGNER,
                "reports",
                "activity",
                "--since",
                "2026-01-01",
                "--until",
                "2026-01-31",
            ]
        )
        == 0
    )
    output = capsys.readouterr().out
    assert "(nothing to show)" in output
    assert "total    0 movements, 0 containers" in output


def test_activity_command_refuses_a_reversed_period(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db_path = tmp_path / "ledger.sqlite"
    entrypoint(["--db", str(db_path), "actors", "add", SIGNER, "--role", "supervisor"])
    capsys.readouterr()
    assert (
        entrypoint(
            [
                "--db",
                str(db_path),
                "reports",
                "activity",
                "--since",
                "2026-02-01",
                "--until",
                "2026-01-01",
            ]
        )
        == 2
    )
    assert "report.period_out_of_order" in capsys.readouterr().err


def test_the_period_answers_for_the_deposit_cash_too(
    database: Database, clock: FixedClock, supervisor: Actor, capsys: pytest.CaptureFixture[str]
) -> None:
    """The money moved with the containers, so the period reports it.

    The totals come from the settlement module's own per-party arithmetic, which is
    the number `reports settlements` prints for the same period.
    """
    with database.transaction() as connection:
        create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind="collected",
            amount_cents=10000,
            occurred_on=date(2026, 2, 3),
        )
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind="refunded",
            amount_cents=3000,
            occurred_on=date(2026, 2, 4),
        )
        expected = settlements.period_totals(
            connection, period_start=date(2026, 2, 1), period_end=date(2026, 2, 28)
        )
    assert [(row[0], row[2], row[3]) for row in expected] == [("ACME", 10000, 3000)]

    code = entrypoint(
        [
            "--db",
            str(database.path),
            "--at",
            AT,
            "--json",
            "reports",
            "activity",
            "--since",
            "2026-02-01",
            "--until",
            "2026-02-28",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["cash_collected_cents"] == 10000
    assert payload["cash_refunded_cents"] == 3000
    assert payload["cash_net_cents"] == 7000
    assert payload["cash_by_party"] == [
        {"party_code": "ACME", "collected_cents": 10000, "refunded_cents": 3000}
    ]


def test_the_period_counts_its_corrections_and_overrides_apart(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A month of fixing entries is not a month of business, and the report has to say so."""
    with depot.transaction() as connection:
        original = movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 12, 2),
            quantity=4,
        )
    with depot.transaction() as connection:
        movement_reversal.reverse(
            connection, clock, actor=supervisor, movement_id=original.id, reason="wrong party"
        )

    found = activity.activity(depot.connection, since=date(2026, 12, 1), until=date(2026, 12, 31))

    assert found.corrections == 1
    assert found.clean_movements == found.movements - 1
    assert found.payload()["corrections"] == 1


def test_a_period_with_no_corrections_says_zero(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 12, 2),
            quantity=4,
        )

    found = activity.activity(depot.connection, since=date(2026, 12, 1), until=date(2026, 12, 31))

    assert found.corrections == 0
    assert found.overrides == 0
    assert found.clean_movements == found.movements
