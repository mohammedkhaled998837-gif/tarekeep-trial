"""Behaviour through the real entry point: text, JSON and exit statuses."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep import __version__
from tarekeep.cli.main import entrypoint
from tarekeep.store.migrations import MIGRATIONS

LATEST_SCHEMA = MIGRATIONS[-1].version

AT = "2026-12-27T09:00:00+00:00"


def run(db: Path, *args: str, at: str = AT) -> int:
    return entrypoint(["--db", str(db), "--at", at, *args])


@pytest.fixture
def ledger(tmp_path: Path) -> Path:
    return tmp_path / "ledger.sqlite"


@pytest.fixture
def signed_in(ledger: Path) -> Path:
    assert run(ledger, "actors", "add", "Nadia Fouad", "--role", "supervisor") == 0
    return ledger


def test_version_is_reported(capsys: pytest.CaptureFixture[str]) -> None:
    assert entrypoint(["--version"]) == 0
    output = capsys.readouterr().out
    assert "tarekeep" in output
    assert __version__ in output


def test_unknown_command_is_unusable_input() -> None:
    assert entrypoint(["nonsense"]) == 2


def test_db_status_creates_and_describes_the_ledger(
    ledger: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(ledger, "db", "status") == 0
    output = capsys.readouterr().out
    assert f"schema version {LATEST_SCHEMA}" in output
    assert "actors" in output
    assert ledger.exists()


def test_db_status_json(ledger: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(ledger, "--json", "db", "status") == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema_version"] == LATEST_SCHEMA
    assert payload["counts"]["actors"] == 0
    assert payload["path"].endswith("ledger.sqlite")


def test_db_migrate_reports_nothing_to_do(ledger: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(ledger, "db", "migrate") == 0
    assert capsys.readouterr().out.strip() == "already up to date"


def test_first_actor_needs_no_signer(signed_in: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(signed_in, "actors", "show", "Nadia Fouad") == 0
    output = capsys.readouterr().out
    assert "act-000001" in output
    assert "supervisor" in output


def test_second_actor_without_a_signer_is_refused(
    signed_in: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(signed_in, "actors", "add", "Hassan Adel") == 1
    assert "actor.bootstrap_closed" in capsys.readouterr().err


def test_signed_in_actor_can_add_an_operator(
    signed_in: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(signed_in, "--actor", "Nadia Fouad", "actors", "add", "Hassan Adel") == 0
    assert "act-000002" in capsys.readouterr().out


def test_write_without_actor_is_unusable(ledger: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(ledger, "parties", "add", "ACME", "Acme") == 2
    assert "input.actor_required" in capsys.readouterr().err


def test_unknown_actor_is_unusable(signed_in: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(signed_in, "--actor", "Nobody", "parties", "add", "ACME", "Acme") == 2
    assert "actor.unknown" in capsys.readouterr().err


def test_json_error_payload_lands_on_stdout(
    signed_in: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(signed_in, "--json", "--actor", "Nadia Fouad", "parties", "add", "1bad", "Acme") == 2
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["error"]["code"] == "input.invalid_code"
    assert "input.invalid_code" in captured.err


def test_party_and_type_round_trip(signed_in: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(signed_in, "--actor", "Nadia Fouad", "parties", "add", "acme", "Acme North Depot") == 0
    )
    assert capsys.readouterr().out.startswith("pty-000001  ACME  Acme North Depot")

    assert (
        run(
            signed_in,
            "--actor",
            "Nadia Fouad",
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
    assert "deposit 30.00 from 2026-01-01" in capsys.readouterr().out

    assert (
        run(
            signed_in,
            "--actor",
            "Nadia Fouad",
            "types",
            "rate",
            "KEG50",
            "--deposit",
            "35.50",
            "--from",
            "2026-03-01",
        )
        == 0
    )
    assert "deposit 35.50 from 2026-03-01" in capsys.readouterr().out

    assert run(signed_in, "--json", "types", "rates", "keg50") == 0
    payload = json.loads(capsys.readouterr().out)
    assert [rate["deposit"] for rate in payload["rates"]] == ["30.00", "35.50"]
    assert payload["type"]["code"] == "KEG50"


def test_rate_that_rewrites_history_is_a_negative_answer(
    signed_in: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            signed_in,
            "--actor",
            "Nadia Fouad",
            "types",
            "add",
            "CRATE",
            "Bakery crate",
            "--deposit",
            "5.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    assert (
        run(
            signed_in,
            "--actor",
            "Nadia Fouad",
            "types",
            "rate",
            "CRATE",
            "--deposit",
            "4.00",
            "--from",
            "2025-06-01",
        )
        == 1
    )
    assert "rate.not_append_only" in capsys.readouterr().err


def test_bad_amount_is_unusable_input(signed_in: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            signed_in,
            "--actor",
            "Nadia Fouad",
            "types",
            "add",
            "CRATE",
            "Bakery crate",
            "--deposit",
            "5.005",
        )
        == 2
    )
    assert "input.invalid_amount" in capsys.readouterr().err


def test_list_output_is_a_table(signed_in: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(signed_in, "--actor", "Nadia Fouad", "parties", "add", "acme", "Acme North Depot")
    run(
        signed_in,
        "--actor",
        "Nadia Fouad",
        "parties",
        "add",
        "bulk",
        "Bulk Haul",
        "--role",
        "carrier",
    )
    capsys.readouterr()
    assert run(signed_in, "parties", "list") == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("CODE")
    assert set(lines[1]) <= {"-", " "}
    assert lines[2].startswith("ACME")
    assert lines[3].startswith("BULK")


def test_empty_list_says_so(signed_in: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(signed_in, "parties", "list") == 0
    assert capsys.readouterr().out.strip() == "(nothing to show)"


def test_the_ledger_path_can_come_from_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "from-env" / "ledger.sqlite"
    monkeypatch.setenv("TAREKEEP_DB", str(target))
    assert entrypoint(["db", "status"]) == 0
    assert str(target) in capsys.readouterr().out


def test_the_log_level_can_come_from_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("TAREKEEP_DB", str(tmp_path / "ledger.sqlite"))
    monkeypatch.setenv("TAREKEEP_LOG_LEVEL", "debug")
    assert entrypoint(["db", "status"]) == 0
    assert "command finished" in capsys.readouterr().err
