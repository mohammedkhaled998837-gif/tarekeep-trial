"""Every command's behaviour through the entry point, text and JSON."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, *args])


@pytest.fixture
def ledger(tmp_path: Path) -> Path:
    return tmp_path / "ledger.sqlite"


@pytest.fixture
def ready(ledger: Path) -> Path:
    assert run(ledger, "actors", "add", SIGNER, "--role", "supervisor") == 0
    assert run(ledger, "--actor", SIGNER, "actors", "add", "Hassan Adel") == 0
    assert run(ledger, "--actor", SIGNER, "parties", "add", "acme", "Acme North Depot") == 0
    assert (
        run(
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
    return ledger


def test_actor_rename_and_deactivate(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(ready, "--actor", SIGNER, "actors", "rename", "Hassan Adel", "Hassan Adel-Rauf") == 0
    assert "Hassan Adel-Rauf" in capsys.readouterr().out
    assert run(ready, "--actor", SIGNER, "actors", "deactivate", "Hassan Adel-Rauf") == 0
    assert "inactive" in capsys.readouterr().out
    assert run(ready, "actors", "list") == 0
    listed = capsys.readouterr().out
    assert "Hassan" not in listed
    assert run(ready, "actors", "list", "--all") == 0
    assert "Hassan Adel-Rauf" in capsys.readouterr().out
    assert run(ready, "--actor", SIGNER, "actors", "activate", "Hassan Adel-Rauf") == 0
    assert "active" in capsys.readouterr().out


def test_actor_cannot_deactivate_itself(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(ready, "--actor", SIGNER, "actors", "deactivate", SIGNER) == 1
    assert "actor.self_deactivation" in capsys.readouterr().err


def test_party_rename_and_status_switch(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(ready, "--actor", SIGNER, "parties", "rename", "ACME", "Acme Central") == 0
    assert "Acme Central" in capsys.readouterr().out
    assert run(ready, "--actor", SIGNER, "parties", "deactivate", "ACME") == 0
    assert "inactive" in capsys.readouterr().out
    assert run(ready, "--actor", SIGNER, "parties", "activate", "ACME") == 0
    assert "active" in capsys.readouterr().out


def test_party_list_filters_by_role(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(ready, "--actor", SIGNER, "parties", "add", "bulk", "Bulk Haul", "--role", "carrier")
        == 0
    )
    capsys.readouterr()
    assert run(ready, "parties", "list", "--role", "carrier") == 0
    output = capsys.readouterr().out
    assert "BULK" in output
    assert "ACME" not in output


def test_type_show_and_list(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(ready, "types", "show", "KEG50") == 0
    shown = capsys.readouterr().out
    assert "Fifty litre keg" in shown
    assert "serial" in shown
    assert run(ready, "types", "list") == 0
    listed = capsys.readouterr().out
    assert "KEG50" in listed
    assert "30.00" in listed


def test_type_rename_retire_and_restore(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(ready, "--actor", SIGNER, "types", "rename", "KEG50", "Steel keg 50") == 0
    assert "Steel keg 50" in capsys.readouterr().out
    assert run(ready, "--actor", SIGNER, "types", "retire", "KEG50") == 0
    assert "retired" in capsys.readouterr().out
    assert run(ready, "types", "list") == 0
    assert "KEG50" not in capsys.readouterr().out
    assert run(ready, "--actor", SIGNER, "types", "restore", "KEG50") == 0
    assert "in service" in capsys.readouterr().out


def test_type_json_payloads(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(ready, "--json", "types", "list") == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["count"] == 1
    assert payload["types"][0]["tracking"] == "serial"


def test_party_show_payload(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(ready, "--json", "parties", "show", "acme") == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["party"]["code"] == "ACME"
    assert payload["party"]["role"] == "customer"


def test_actor_list_json(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(ready, "--json", "actors", "list") == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["count"] == 2
    assert {actor["role"] for actor in payload["actors"]} == {"supervisor", "operator"}


def test_operator_may_not_register_a_party(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(ready, "--actor", "Hassan Adel", "parties", "add", "nope", "Nope Ltd") == 1
    assert "actor.not_permitted" in capsys.readouterr().err


def test_missing_reference_is_unusable(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(ready, "parties", "show", "GHOST") == 2
    assert "party.unknown" in capsys.readouterr().err


def test_db_status_counts_everything(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(ready, "--json", "db", "status") == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["counts"]["actors"] == 2
    assert payload["counts"]["parties"] == 1
    assert payload["counts"]["container_types"] == 1
    assert payload["counts"]["deposit_rates"] == 1
    assert payload["counts"]["audit_events"] == 4


def test_party_deposit_limit_command(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(ready, "--actor", SIGNER, "parties", "limit", "ACME", "--deposit-limit", "500.00") == 0
    )
    assert "deposit limit 500.00" in capsys.readouterr().out
    assert run(ready, "--json", "parties", "show", "ACME") == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["party"]["deposit_limit_cents"] == 50000
    assert run(ready, "--actor", SIGNER, "parties", "limit", "ACME", "--clear") == 0
    assert "deposit limit -" in capsys.readouterr().out


def test_party_deposit_limit_needs_one_choice(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(ready, "--actor", SIGNER, "parties", "limit", "ACME") == 2
    assert "input.missing_option" in capsys.readouterr().err
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "parties",
            "limit",
            "ACME",
            "--clear",
            "--deposit-limit",
            "5.00",
        )
        == 2
    )
    assert "input.conflicting_options" in capsys.readouterr().err
