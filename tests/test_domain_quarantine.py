"""Containers waiting for inspection, and how long they have waited."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint
from tarekeep.clock import FixedClock
from tarekeep.domain import quarantine
from tarekeep.domain.container_types import create_type
from tarekeep.domain.containers import register
from tarekeep.domain.movement_writeoffs import quarantine as quarantine_container
from tarekeep.domain.movement_writeoffs import release
from tarekeep.domain.parties import create_party
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database

JANUARY = date(2026, 1, 1)
AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


@pytest.fixture
def depot(database: Database, clock: FixedClock, supervisor: Actor) -> Database:
    """One crate quarantined on 5 January and one on 20 January, one released."""
    with database.transaction() as connection:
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
        create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        for serial in ("C-1", "C-2", "C-3"):
            register(
                connection,
                clock,
                actor=supervisor,
                serial=serial,
                type_reference="CRATE",
                acquired_on=JANUARY,
            )
        quarantine_container(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            occurred_on=date(2026, 1, 5),
            serials=("C-1",),
        )
        quarantine_container(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            occurred_on=date(2026, 1, 20),
            serials=("C-2",),
        )
        quarantine_container(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            occurred_on=date(2026, 1, 10),
            serials=("C-3",),
        )
        release(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            occurred_on=date(2026, 1, 15),
            serials=("C-3",),
        )
    return database


def test_waiting_containers_are_oldest_first(depot: Database) -> None:
    found = quarantine.waiting(depot.connection, as_of=date(2026, 2, 1))
    assert [item.serial for item in found] == ["C-1", "C-2"]
    assert found[0].since == date(2026, 1, 5)
    assert found[0].days_waiting == 27
    assert found[1].days_waiting == 12


def test_a_released_container_is_not_waiting(depot: Database) -> None:
    found = quarantine.waiting(depot.connection, as_of=date(2026, 2, 1))
    assert "C-3" not in [item.serial for item in found]


def test_an_empty_quarantine_says_so(depot: Database) -> None:
    found = quarantine.waiting(depot.connection, as_of=date(2026, 1, 4))
    assert found == []


def test_the_command_prints_the_list(depot: Database, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        entrypoint(
            ["--db", str(depot.path), "--at", AT, "reports", "quarantine", "--as-of", "2026-02-01"]
        )
        == 0
    )
    output = capsys.readouterr().out
    assert "C-1" in output
    assert "27" in output
    assert "2 container(s) waiting for inspection" in output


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
                "quarantine",
                "--as-of",
                "2026-02-01",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["count"] == 2
    assert payload["waiting"][0]["serial"] == "C-1"


def test_the_quarantine_list_can_be_written_as_csv(
    depot: Database, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "quarantine.csv"
    assert (
        entrypoint(
            [
                "--db",
                str(depot.path),
                "--at",
                AT,
                "reports",
                "quarantine",
                "--as-of",
                "2026-02-01",
                "--out",
                str(target),
            ]
        )
        == 0
    )
    assert "wrote 2 row(s)" in capsys.readouterr().out
    lines = target.read_text().splitlines()
    assert lines[0] == "serial,type,since,days_waiting,value_cents"
    assert lines[1] == "C-1,CRATE,2026-01-05,27,5.00"
