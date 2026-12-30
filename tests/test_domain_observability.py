"""Health and metrics: what a supervisor polls and what a collector scrapes."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint
from tarekeep.clock import FixedClock
from tarekeep.domain import movements, observability
from tarekeep.domain.container_types import create_type
from tarekeep.domain.containers import register
from tarekeep.domain.parties import create_party
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database

JANUARY = date(2026, 1, 1)
AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


@pytest.fixture
def depot(database: Database, clock: FixedClock, supervisor: Actor) -> Database:
    """One keg issued and one pallet taken in, so both states are populated."""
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
        movements.intake(
            connection,
            clock,
            actor=supervisor,
            type_reference="PAL",
            occurred_on=date(2026, 1, 6),
            quantity=2,
        )
    return database


def test_a_healthy_installation_says_so_and_exits_zero(
    depot: Database, capsys: pytest.CaptureFixture[str]
) -> None:
    assert entrypoint(["--db", str(depot.path), "--at", AT, "db", "healthcheck"]) == 0
    output = capsys.readouterr().out
    assert output.strip().endswith("healthy")
    assert "FAIL" not in output


def test_an_inconsistent_ledger_is_unhealthy(
    depot: Database, capsys: pytest.CaptureFixture[str]
) -> None:
    with depot.transaction() as connection:
        connection.execute("UPDATE containers SET holder_party_id = NULL WHERE serial = 'K-1'")
    assert entrypoint(["--db", str(depot.path), "--at", AT, "db", "healthcheck"]) == 1
    captured = capsys.readouterr()
    assert "unhealthy" in captured.out
    assert "health.unhealthy" in captured.err


def test_health_names_a_schema_that_is_behind(depot: Database) -> None:
    with depot.transaction() as connection:
        connection.execute(
            "DELETE FROM schema_migrations "
            "WHERE version = (SELECT max(version) FROM schema_migrations)"
        )
        found = observability.health(connection, path=str(depot.path))
    assert not found.ok
    assert found.schema_version < found.expected_schema_version


def test_health_payload_is_machine_readable(
    depot: Database, capsys: pytest.CaptureFixture[str]
) -> None:
    assert entrypoint(["--db", str(depot.path), "--at", AT, "--json", "db", "healthcheck"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["schema_version"] == payload["expected_schema_version"]
    assert {check["name"] for check in payload["checks"]} >= {"movements_match_holdings"}


def test_metrics_read_the_pool(depot: Database) -> None:
    body = observability.metrics(depot.connection, movements_since=JANUARY)
    assert 'tarekeep_containers{state="issued"} 1' in body
    assert 'tarekeep_containers{state="available"} 0' in body
    assert "tarekeep_deposit_value_cents 3000" in body
    assert 'tarekeep_movements_recorded{window="all"} 2' in body
    assert 'tarekeep_movements_recorded{window="since"} 2' in body
    assert "tarekeep_schema_version " in body
    last = next(
        line
        for line in body.splitlines()
        if line.startswith("tarekeep_last_movement_timestamp_seconds ")
    )
    assert int(last.split()[1]) > 0


def test_metrics_are_valid_text_exposition(depot: Database) -> None:
    body = observability.metrics(depot.connection, movements_since=JANUARY)
    samples = 0
    for line in body.splitlines():
        if not line:
            continue
        assert not line.startswith(" ") and not line.endswith(" ")
        if line.startswith("#"):
            assert line.split()[0] in {"#"} or line.startswith(("# HELP ", "# TYPE "))
            continue
        name, _, value = line.rpartition(" ")
        assert name, line
        int(value)
        samples += 1
    assert samples >= 6


def test_the_metrics_command_writes_a_file_a_collector_can_read(
    depot: Database, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "tarekeep.prom"
    assert (
        entrypoint(
            [
                "--db",
                str(depot.path),
                "--at",
                AT,
                "ledger",
                "metrics",
                "--out",
                str(target),
            ]
        )
        == 0
    )
    assert "wrote" in capsys.readouterr().out
    assert 'tarekeep_containers{state="issued"} 1' in target.read_text()


def test_the_metrics_command_can_write_to_stdout(
    depot: Database, capsys: pytest.CaptureFixture[str]
) -> None:
    assert entrypoint(["--db", str(depot.path), "--at", AT, "ledger", "metrics"]) == 0
    assert "tarekeep_deposit_value_cents 3000" in capsys.readouterr().out
