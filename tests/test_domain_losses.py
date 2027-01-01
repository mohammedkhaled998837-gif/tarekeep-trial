"""Where the pool leaks: losses by party and type over a period."""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint
from tarekeep.clock import FixedClock
from tarekeep.domain import losses, movements
from tarekeep.domain.container_types import change_rate, create_type
from tarekeep.domain.containers import register
from tarekeep.domain.movement_writeoffs import quarantine, release, write_off
from tarekeep.domain.parties import create_party, require_party
from tarekeep.errors import InputError
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database

JANUARY = date(2026, 1, 1)
AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def _seed_types_and_parties(
    connection: sqlite3.Connection, clock: FixedClock, supervisor: Actor
) -> None:
    """A serial keg at 30.00, a serial crate at 5.00, and two customers."""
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
    create_type(
        connection,
        clock,
        actor=supervisor,
        code="CRATE",
        name="Bakery crate",
        tracking=Tracking.SERIAL,
        deposit_cents=500,
        effective_from=JANUARY,
    )
    for code, name in (("ACME", "Acme"), ("BETA", "Beta Foods")):
        create_party(
            connection,
            clock,
            actor=supervisor,
            code=code,
            name=name,
            role=PartyRole.CUSTOMER,
        )


def _seed_issues(connection: sqlite3.Connection, clock: FixedClock, supervisor: Actor) -> None:
    """Three containers out with two customers."""
    for serial, type_code, party in (
        ("K-1", "KEG50", "ACME"),
        ("C-1", "CRATE", "BETA"),
        ("C-2", "CRATE", "BETA"),
    ):
        register(
            connection,
            clock,
            actor=supervisor,
            serial=serial,
            type_reference=type_code,
            acquired_on=JANUARY,
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference=type_code,
            party_reference=party,
            occurred_on=date(2026, 1, 5),
            serials=(serial,),
        )


def _seed_losses(connection: sqlite3.Connection, clock: FixedClock, supervisor: Actor) -> None:
    """One keg written off, one crate written off, one crate quarantined and released."""
    write_off(
        connection,
        clock,
        actor=supervisor,
        type_reference="KEG50",
        party_reference="ACME",
        occurred_on=date(2026, 1, 20),
        serials=("K-1",),
        note="not on the customer's yard",
    )
    write_off(
        connection,
        clock,
        actor=supervisor,
        type_reference="CRATE",
        party_reference="BETA",
        occurred_on=date(2026, 1, 22),
        serials=("C-1",),
    )
    quarantine(
        connection,
        clock,
        actor=supervisor,
        type_reference="CRATE",
        party_reference="BETA",
        occurred_on=date(2026, 1, 23),
        serials=("C-2",),
    )
    release(
        connection,
        clock,
        actor=supervisor,
        type_reference="CRATE",
        occurred_on=date(2026, 1, 24),
        serials=("C-2",),
    )


@pytest.fixture
def depot(database: Database, clock: FixedClock, supervisor: Actor) -> Database:
    """Two customers, one keg lost at the first and one crate lost at the second."""
    with database.transaction() as connection:
        _seed_types_and_parties(connection, clock, supervisor)
        _seed_issues(connection, clock, supervisor)
        _seed_losses(connection, clock, supervisor)
    return database


def test_losses_are_grouped_by_party_and_type(depot: Database) -> None:
    found = losses.losses(depot.connection, period_start=JANUARY, period_end=date(2026, 1, 31))
    assert [(row.party_code, row.type_code) for row in found.rows] == [
        ("BETA", "CRATE"),
        ("ACME", "KEG50"),
    ]
    assert found.quantity == 2, "the released crate is not a loss"
    assert found.value_cents == 3500
    assert found.rows[0].damaged == 1
    assert found.rows[0].movements == 2


def test_the_period_bounds_are_respected(depot: Database) -> None:
    found = losses.losses(
        depot.connection, period_start=date(2026, 1, 21), period_end=date(2026, 1, 31)
    )
    assert [row.party_code for row in found.rows] == ["BETA"]
    assert found.value_cents == 500


def test_filters_narrow_the_report(depot: Database) -> None:
    with depot.transaction() as connection:
        acme = require_party(connection, "ACME")
    found = losses.losses(
        depot.connection, period_start=JANUARY, period_end=date(2026, 1, 31), party_id=acme.id
    )
    assert [row.party_code for row in found.rows] == ["ACME"]


def test_a_reversed_period_is_refused(depot: Database) -> None:
    with pytest.raises(InputError) as caught:
        losses.losses(depot.connection, period_start=date(2026, 2, 1), period_end=date(2026, 1, 1))
    assert caught.value.code == "report.period_out_of_order"


def test_the_command_prints_the_report(depot: Database, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        entrypoint(
            [
                "--db",
                str(depot.path),
                "--at",
                AT,
                "reports",
                "losses",
                "--from",
                "2026-01-01",
                "--to",
                "2026-01-31",
            ]
        )
        == 0
    )
    output = capsys.readouterr().out
    assert "ACME" in output and "KEG50" in output
    assert "total 2 container(s), 35.00" in output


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
                "losses",
                "--from",
                "2026-01-01",
                "--to",
                "2026-01-31",
                "--type",
                "KEG50",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["quantity"] == 1
    assert payload["rows"][0]["party_code"] == "ACME"


def test_losses_can_be_written_as_csv(
    depot: Database, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "losses.csv"
    assert (
        entrypoint(
            [
                "--db",
                str(depot.path),
                "--at",
                AT,
                "reports",
                "losses",
                "--from",
                "2026-01-01",
                "--to",
                "2026-01-31",
                "--out",
                str(target),
            ]
        )
        == 0
    )
    assert "wrote 2 row(s)" in capsys.readouterr().out
    lines = target.read_text().splitlines()
    assert lines[0] == "party_code,party_name,type,quantity,value,movements,lost,damaged,scrapped"
    assert lines[1].startswith("BETA,Beta Foods,CRATE,1,")


def test_a_loss_is_valued_at_the_rate_its_lot_carried(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The report says it values each loss at its own lot; a rate rise must not move it.

    The keg was issued at 30.00 and lost after the price went to 40.00. The
    deposit the operator lost is the one it charged, not the one it charges now.
    """
    with depot.transaction() as connection:
        change_rate(
            connection,
            clock,
            actor=supervisor,
            reference="CRATE",
            deposit_cents=900,
            effective_from=date(2026, 1, 15),
        )
        found = losses.losses(connection, period_start=JANUARY, period_end=date(2026, 1, 31))
    by_type = {row.type_code: row.value_cents for row in found.rows}
    assert by_type["CRATE"] == 500, "one crate at 5.00 and no charge for damage"
