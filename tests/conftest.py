"""Shared fixtures: a still clock, a migrated database and a signed-in supervisor."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint
from tarekeep.clock import FixedClock
from tarekeep.domain import movements
from tarekeep.domain.actors import create_actor
from tarekeep.domain.container_types import create_type
from tarekeep.domain.containers import register
from tarekeep.domain.parties import create_party
from tarekeep.spec.enums import ActorRole, PartyRole, Tracking
from tarekeep.spec.models import Actor, ContainerType, Party
from tarekeep.store import Database

JANUARY = date(2026, 1, 1)

MOMENT = datetime(2026, 12, 27, 9, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(MOMENT)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "ledger" / "tarekeep.sqlite"


@pytest.fixture
def database(db_path: Path, clock: FixedClock) -> Iterator[Database]:
    database = Database.open(db_path, clock)
    try:
        yield database
    finally:
        database.close()


@pytest.fixture
def supervisor(database: Database, clock: FixedClock) -> Actor:
    with database.transaction() as connection:
        return create_actor(
            connection,
            clock,
            name="Nadia Fouad",
            role=ActorRole.SUPERVISOR,
            created_by=None,
        )


@pytest.fixture
def second_supervisor(database: Database, clock: FixedClock, supervisor: Actor) -> Actor:
    with database.transaction() as connection:
        return create_actor(
            connection,
            clock,
            name="Rami Halim",
            role=ActorRole.SUPERVISOR,
            created_by=supervisor,
        )


@pytest.fixture
def operator(database: Database, clock: FixedClock, supervisor: Actor) -> Actor:
    with database.transaction() as connection:
        return create_actor(
            connection,
            clock,
            name="Hassan Adel",
            role=ActorRole.OPERATOR,
            created_by=supervisor,
        )


@pytest.fixture
def auditor(database: Database, clock: FixedClock, supervisor: Actor) -> Actor:
    with database.transaction() as connection:
        return create_actor(
            connection,
            clock,
            name="Mona Sherif",
            role=ActorRole.AUDITOR,
            created_by=supervisor,
        )


NOVEMBER = datetime(2026, 11, 1, tzinfo=timezone.utc).date()


@pytest.fixture
def depot(database: Database, clock: FixedClock, supervisor: Actor) -> Database:
    """One crate type at 5.00, two customers, a hundred crates on site."""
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
        for code, name in (("ACME", "Acme Bakeries"), ("BORE", "Borealis Foods")):
            create_party(
                connection,
                clock,
                actor=supervisor,
                code=code,
                name=name,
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


CLI_AT = "2026-12-27T09:00:00+00:00"
CLI_SIGNER = "Nadia Fouad"


def run_cli(db: Path, *args: str) -> int:
    """Run one command against a ledger as the signed-in supervisor."""
    return entrypoint(["--db", str(db), "--at", CLI_AT, "--actor", CLI_SIGNER, *args])


@pytest.fixture
def cli_depot(tmp_path: Path) -> Path:
    """A ledger seeded through the command line: one crate type, one customer, stock."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", CLI_SIGNER, "--role", "supervisor"]) == 0
    assert (
        run_cli(
            db,
            "types",
            "add",
            "CRATE",
            "Bakery crate",
            "--tracking",
            "pooled",
            "--deposit",
            "5.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    assert run_cli(db, "parties", "add", "ACME", "Acme Bakeries") == 0
    assert (
        run_cli(
            db, "movements", "intake", "--type", "CRATE", "--quantity", "50", "--on", "2026-12-01"
        )
        == 0
    )
    assert (
        run_cli(
            db,
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "ACME",
            "--quantity",
            "10",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    return db


@dataclass(frozen=True)
class World:
    """A small operator: two container types, three parties, three kegs."""

    keg: ContainerType
    crate: ContainerType
    acme: Party
    beta: Party
    carrier: Party


@pytest.fixture
def world(database: Database, clock: FixedClock, supervisor: Actor) -> World:
    with database.transaction() as connection:
        keg = create_type(
            connection,
            clock,
            actor=supervisor,
            code="KEG50",
            name="Fifty litre keg",
            tracking=Tracking.SERIAL,
            deposit_cents=3000,
            effective_from=JANUARY,
        )
        crate = create_type(
            connection,
            clock,
            actor=supervisor,
            code="CRATE",
            name="Bakery crate",
            tracking=Tracking.POOLED,
            deposit_cents=500,
            effective_from=JANUARY,
        )
        acme = create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        beta = create_party(
            connection, clock, actor=supervisor, code="BETA", name="Beta", role=PartyRole.CUSTOMER
        )
        carrier = create_party(
            connection, clock, actor=supervisor, code="HAUL", name="Haul", role=PartyRole.CARRIER
        )
        for serial in ("K-1", "K-2", "K-3"):
            register(
                connection,
                clock,
                actor=supervisor,
                serial=serial,
                type_reference="KEG50",
                acquired_on=JANUARY,
            )
        # Pooled stock: the operator holds 100 crates on site.
        connection.execute(
            "INSERT INTO pool_balances (type_id, party_id, quantity) VALUES (?, NULL, 100)",
            (crate.id,),
        )
    return World(keg=keg, crate=crate, acme=acme, beta=beta, carrier=carrier)


@pytest.fixture
def ledger(database: Database, clock: FixedClock, supervisor: Actor) -> Database:
    """A small but fully exercised ledger: serial and pooled, in and out."""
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
            code="CRATE",
            name="Bakery crate",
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
        movements.intake(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            occurred_on=JANUARY,
            quantity=50,
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1",),
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=JANUARY,
            quantity=20,
        )
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=JANUARY,
            quantity=5,
        )
    return database
