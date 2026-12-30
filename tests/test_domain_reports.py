"""Ageing, the write-off run and the reports that show them."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint
from tarekeep.clock import FixedClock
from tarekeep.domain import aged_loss, ageing, movements, periods, settings
from tarekeep.domain.container_types import create_type
from tarekeep.domain.containers import register
from tarekeep.domain.holding_queries import exposure_cents
from tarekeep.domain.parties import create_party
from tarekeep.errors import InputError, RuleViolation
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor, Party
from tarekeep.store import Database

JANUARY = date(2026, 1, 1)
AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


@pytest.fixture
def issued(database: Database, clock: FixedClock, supervisor: Actor) -> Party:
    """A customer holding one keg issued on 5 January 2026."""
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
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 5),
            serials=("K-1",),
        )
    return customer


def test_ageing_buckets_a_holding_by_its_age(database: Database, issued: Party) -> None:
    rows = ageing.rows(database.connection, as_of=date(2026, 3, 1))
    assert len(rows) == 1
    assert rows[0].age_days == 55
    assert rows[0].bucket == "31-60"
    assert rows[0].quantity == 1
    assert rows[0].value_cents == 3000


def test_ageing_bucket_edges() -> None:
    assert ageing.bucket_for(0) == "0-30"
    assert ageing.bucket_for(30) == "0-30"
    assert ageing.bucket_for(31) == "31-60"
    assert ageing.bucket_for(90) == "61-90"
    assert ageing.bucket_for(181) == "180+"
    assert ageing.bucket_for(4000) == "180+"


def test_bucket_totals_keep_empty_buckets(database: Database, issued: Party) -> None:
    rows = ageing.rows(database.connection, as_of=date(2026, 3, 1))
    totals = ageing.bucket_totals(rows)
    assert totals == {"0-30": 0, "31-60": 3000, "61-90": 0, "91-180": 0, "180+": 0}


def test_a_dry_run_charges_nothing(
    database: Database, clock: FixedClock, supervisor: Actor, issued: Party
) -> None:
    with database.transaction() as connection:
        outcome = aged_loss.run(
            connection, clock, actor=supervisor, as_of=date(2026, 12, 27), dry_run=True
        )
    assert outcome.holdings == 1
    assert outcome.value_cents == 3000
    assert outcome.movements == ()
    assert exposure_cents(database.connection, party_id=issued.id) == 3000


def test_the_run_charges_the_oldest_lots(
    database: Database, clock: FixedClock, supervisor: Actor, issued: Party
) -> None:
    with database.transaction() as connection:
        outcome = aged_loss.run(
            connection, clock, actor=supervisor, as_of=date(2026, 12, 27), dry_run=False
        )
    assert outcome.quantity == 1
    assert len(outcome.movements) == 1
    assert exposure_cents(database.connection, party_id=issued.id) == 0
    row = database.connection.execute(
        "SELECT kind, quantity, from_party_id FROM movements WHERE id = ?",
        (outcome.movements[0],),
    ).fetchone()
    assert row["kind"] == "loss"
    assert row["quantity"] == 1
    assert row["from_party_id"] == issued.id


def test_a_second_run_on_the_same_day_finds_nothing(
    database: Database, clock: FixedClock, supervisor: Actor, issued: Party
) -> None:
    with database.transaction() as connection:
        aged_loss.run(connection, clock, actor=supervisor, as_of=date(2026, 12, 27), dry_run=False)
        again = aged_loss.run(
            connection, clock, actor=supervisor, as_of=date(2026, 12, 27), dry_run=False
        )
    assert again.holdings == 0
    assert again.quantity == 0
    assert again.movements == ()


def test_holdings_inside_the_window_are_left_alone(
    database: Database, clock: FixedClock, supervisor: Actor, issued: Party
) -> None:
    with database.transaction() as connection:
        outcome = aged_loss.run(
            connection, clock, actor=supervisor, as_of=date(2026, 3, 1), dry_run=False
        )
    assert outcome.holdings == 0
    assert exposure_cents(database.connection, party_id=issued.id) == 3000


def test_an_operator_may_not_charge_a_write_off(
    database: Database, clock: FixedClock, operator: Actor, issued: Party
) -> None:
    with database.transaction() as connection, pytest.raises(RuleViolation) as caught:
        aged_loss.run(connection, clock, actor=operator, as_of=date(2026, 12, 27), dry_run=True)
    assert caught.value.code == "actor.not_permitted"


def test_settings_are_read_and_written(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    assert settings.read(database.connection, settings.AGED_LOSS_DAYS) == "120"
    with database.transaction() as connection:
        settings.write(connection, clock, actor=supervisor, key=settings.AGED_LOSS_DAYS, value="90")
    assert settings.aged_loss_days(database.connection) == 90


@pytest.mark.parametrize("value", ["ninety", "0", "-5"])
def test_a_bad_window_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor, value: str
) -> None:
    with database.transaction() as connection, pytest.raises(InputError) as caught:
        settings.write(
            connection, clock, actor=supervisor, key=settings.AGED_LOSS_DAYS, value=value
        )
    assert caught.value.code == "setting.invalid_value"


def test_an_unknown_setting_is_refused(database: Database) -> None:
    with pytest.raises(InputError) as caught:
        settings.read(database.connection, "aged_loss.nonsense")
    assert caught.value.code == "setting.unknown"


def _run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, *args])


@pytest.fixture
def cli_ready(tmp_path: Path) -> Path:
    ledger = tmp_path / "ledger.sqlite"
    assert _run(ledger, "actors", "add", SIGNER, "--role", "supervisor") == 0
    assert _run(ledger, "--actor", SIGNER, "parties", "add", "acme", "Acme North") == 0
    assert (
        _run(
            ledger,
            "--actor",
            SIGNER,
            "types",
            "add",
            "KEG50",
            "Fifty litre keg",
            "--deposit",
            "30.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    assert (
        _run(
            ledger,
            "--actor",
            SIGNER,
            "containers",
            "register",
            "K-1",
            "--type",
            "KEG50",
            "--acquired",
            "2026-01-01",
        )
        == 0
    )
    assert (
        _run(
            ledger,
            "--actor",
            SIGNER,
            "movements",
            "issue",
            "--type",
            "KEG50",
            "--party",
            "ACME",
            "--serial",
            "K-1",
            "--on",
            "2026-01-05",
        )
        == 0
    )
    return ledger


def test_exposure_report(cli_ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(cli_ready, "reports", "exposure") == 0
    output = capsys.readouterr().out
    assert "ACME" in output
    assert "30.00" in output


def test_ageing_report_json(cli_ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(cli_ready, "--json", "reports", "ageing", "--as-of", "2026-03-01") == 0
    payload = json.loads(capsys.readouterr().out)
    buckets = {bucket["bucket"]: bucket["value_cents"] for bucket in payload["buckets"]}
    assert buckets["31-60"] == 3000


def test_aged_loss_command_previews_then_charges(
    cli_ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run(cli_ready, "--actor", SIGNER, "reports", "aged-loss", "--as-of", "2026-12-27") == 0
    assert "would charge 30.00" in capsys.readouterr().out
    assert (
        _run(
            cli_ready,
            "--actor",
            SIGNER,
            "reports",
            "aged-loss",
            "--as-of",
            "2026-12-27",
            "--apply",
        )
        == 0
    )
    assert "charged" in capsys.readouterr().out
    assert _run(cli_ready, "reports", "exposure") == 0
    assert "0.00" in capsys.readouterr().out


def test_settings_commands(cli_ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(cli_ready, "reports", "settings", "aged_loss.days") == 0
    assert "120" in capsys.readouterr().out
    assert _run(cli_ready, "--actor", SIGNER, "reports", "set", "aged_loss.days", "90") == 0
    assert "aged_loss.days = 90" in capsys.readouterr().out


def test_pool_report_lists_states(cli_ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(cli_ready, "reports", "pool") == 0
    assert "issued" in capsys.readouterr().out


def test_headroom_report_lists_capped_parties(
    cli_ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        _run(cli_ready, "--actor", SIGNER, "parties", "limit", "ACME", "--deposit-limit", "100.00")
        == 0
    )
    capsys.readouterr()
    assert _run(cli_ready, "reports", "headroom") == 0
    output = capsys.readouterr().out
    assert "ACME" in output
    assert "30.00" in output
    assert "70.00" in output


def test_headroom_report_json(cli_ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _run(cli_ready, "--actor", SIGNER, "parties", "limit", "ACME", "--deposit-limit", "100.00")
    capsys.readouterr()
    assert _run(cli_ready, "--json", "reports", "headroom") == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["count"] == 1
    assert payload["parties"][0]["headroom"] == "70.00"


def test_the_write_off_cannot_land_in_a_closed_period(
    database: Database, clock: FixedClock, supervisor: Actor, issued: Party
) -> None:
    """Aged loss books a movement, so the close refuses it like any other."""
    with database.transaction() as connection:
        periods.close(
            connection,
            clock,
            actor=supervisor,
            period_start=date(2026, 12, 1),
            period_end=date(2026, 12, 31),
        )
    with database.transaction() as connection, pytest.raises(RuleViolation) as caught:
        aged_loss.run(connection, clock, actor=supervisor, as_of=date(2026, 12, 27), dry_run=False)
    assert caught.value.code == "period.closed"
    assert exposure_cents(database.connection, party_id=issued.id) == 3000


def test_exposure_can_be_read_for_one_type(
    database: Database, issued: Party, capsys: pytest.CaptureFixture[str]
) -> None:
    """A depot with kegs and crates asks about one of them, not the total."""
    assert (
        entrypoint(
            [
                "--db",
                str(database.path),
                "--at",
                AT,
                "reports",
                "exposure",
                "--type",
                "KEG50",
            ]
        )
        == 0
    )
    assert "total 30.00" in capsys.readouterr().out
    assert (
        entrypoint(
            [
                "--db",
                str(database.path),
                "--at",
                AT,
                "--json",
                "reports",
                "exposure",
                "--type",
                "KEG50",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["type"] == "KEG50"
    assert payload["total_value_cents"] == 3000


def test_exposure_can_be_written_as_csv(
    database: Database, issued: Party, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The accountant wants the same numbers in a grid."""
    target = tmp_path / "exposure.csv"
    assert (
        entrypoint(
            ["--db", str(database.path), "--at", AT, "reports", "exposure", "--out", str(target)]
        )
        == 0
    )
    assert "wrote 1 row(s)" in capsys.readouterr().out
    lines = target.read_text().splitlines()
    assert lines[0] == "code,name,quantity,value"
    assert lines[1].startswith("ACME,Acme,1,")


def test_ageing_can_be_written_as_csv(
    database: Database, issued: Party, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "ageing.csv"
    assert (
        entrypoint(
            [
                "--db",
                str(database.path),
                "--at",
                AT,
                "reports",
                "ageing",
                "--as-of",
                "2026-03-01",
                "--out",
                str(target),
            ]
        )
        == 0
    )
    assert "wrote 5 row(s)" in capsys.readouterr().out
    lines = target.read_text().splitlines()
    assert lines[0] == "bucket,quantity,value"
    assert lines[1] == "0-30,0,0.00"
    assert lines[2] == "31-60,1,30.00"


def test_exposure_can_be_grouped_by_type(
    database: Database, issued: Party, capsys: pytest.CaptureFixture[str]
) -> None:
    """The same liability cut the other way: what is tied up in what."""
    assert (
        entrypoint(["--db", str(database.path), "--at", AT, "reports", "exposure", "--by", "type"])
        == 0
    )
    output = capsys.readouterr().out
    assert "KEG50" in output
    assert "total 30.00" in output
    assert (
        entrypoint(
            [
                "--db",
                str(database.path),
                "--at",
                AT,
                "--json",
                "reports",
                "exposure",
                "--by",
                "type",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["by"] == "type"
    assert payload["types"][0]["code"] == "KEG50"
    assert payload["total_value_cents"] == 3000


def test_ageing_can_be_cut_by_party(
    database: Database, issued: Party, capsys: pytest.CaptureFixture[str]
) -> None:
    """The bucket total says how much is old; this says whose it is."""
    assert (
        entrypoint(
            [
                "--db",
                str(database.path),
                "--at",
                AT,
                "reports",
                "ageing",
                "--as-of",
                "2026-03-01",
                "--by",
                "party",
            ]
        )
        == 0
    )
    output = capsys.readouterr().out
    assert "ACME" in output
    assert "31-60" in output
    assert "30.00" in output


def test_ageing_can_be_cut_by_type(
    database: Database, issued: Party, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        entrypoint(
            [
                "--db",
                str(database.path),
                "--at",
                AT,
                "--json",
                "reports",
                "ageing",
                "--as-of",
                "2026-03-01",
                "--by",
                "type",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["by"] == "type"
    assert payload["groups"][0]["code"] == "KEG50"
    assert payload["groups"][0]["buckets"]["31-60"] == 3000
    assert payload["groups"][0]["quantity"] == 1


def test_ageing_by_party_can_be_written_as_csv(
    database: Database, issued: Party, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "ageing-by-party.csv"
    assert (
        entrypoint(
            [
                "--db",
                str(database.path),
                "--at",
                AT,
                "reports",
                "ageing",
                "--as-of",
                "2026-03-01",
                "--by",
                "party",
                "--out",
                str(target),
            ]
        )
        == 0
    )
    assert "wrote 1 row(s)" in capsys.readouterr().out
    header = target.read_text().splitlines()[0]
    assert header == "code,name,0-30,31-60,61-90,91-180,180+,total"
