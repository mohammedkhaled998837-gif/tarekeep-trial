"""Container and movement commands through the entry point."""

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
def ready(tmp_path: Path) -> Path:
    ledger = tmp_path / "ledger.sqlite"
    assert run(ledger, "actors", "add", SIGNER, "--role", "supervisor") == 0
    assert run(ledger, "--actor", SIGNER, "parties", "add", "acme", "Acme North") == 0
    assert run(ledger, "--actor", SIGNER, "parties", "add", "beta", "Beta Foods") == 0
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
    assert (
        run(
            ledger,
            "--actor",
            SIGNER,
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
    assert (
        run(
            ledger,
            "--actor",
            SIGNER,
            "movements",
            "intake",
            "--type",
            "CRATE",
            "--quantity",
            "100",
            "--on",
            "2026-01-01",
        )
        == 0
    )
    for serial in ("K-1", "K-2"):
        assert (
            run(
                ledger,
                "--actor",
                SIGNER,
                "containers",
                "register",
                serial,
                "--type",
                "KEG50",
                "--acquired",
                "2026-01-01",
            )
            == 0
        )
    return ledger


def test_register_and_show_a_container(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(ready, "containers", "show", "k-1") == 0
    output = capsys.readouterr().out
    assert "serial     K-1" in output
    assert "state      available" in output
    assert "holder     -" in output


def test_container_list_filters(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(ready, "containers", "list") == 0
    listed = capsys.readouterr().out
    assert "K-1" in listed and "K-2" in listed
    assert run(ready, "containers", "list", "--state", "issued") == 0
    assert capsys.readouterr().out.strip() == "(nothing to show)"


def test_issue_and_return_through_the_cli(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            ready,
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
            "--serial",
            "K-2",
            "--on",
            "2026-01-05",
        )
        == 0
    )
    issued = capsys.readouterr().out
    assert issued.startswith("mov-")
    assert "issue  2 x KEG50" in issued

    assert run(ready, "containers", "list", "--holder", "ACME") == 0
    assert "K-1" in capsys.readouterr().out

    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "movements",
            "return",
            "--type",
            "KEG50",
            "--party",
            "ACME",
            "--serial",
            "K-1",
            "--on",
            "2026-02-01",
        )
        == 0
    )
    assert "return  1 x KEG50" in capsys.readouterr().out


def test_issue_without_a_signer_is_unusable(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(ready, "movements", "issue", "--type", "KEG50", "--party", "ACME", "--serial", "K-1")
        == 2
    )
    assert "input.actor_required" in capsys.readouterr().err


def test_quantity_on_a_serial_type_is_unusable(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "movements",
            "issue",
            "--type",
            "KEG50",
            "--party",
            "ACME",
            "--quantity",
            "2",
        )
        == 2
    )
    assert "input.quantity_on_serial_type" in capsys.readouterr().err


def test_pooled_issue_takes_a_quantity(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "ACME",
            "--quantity",
            "10",
        )
        == 0
    )
    assert "issue  10 x CRATE" in capsys.readouterr().out


def test_pooled_issue_beyond_the_balance_is_a_negative_answer(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "ACME",
            "--quantity",
            "50",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "BETA",
            "--quantity",
            "500",
        )
        == 1
    )
    assert "pool.insufficient" in capsys.readouterr().err


def test_transfer_between_parties(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(
        ready,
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
    )
    capsys.readouterr()
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "movements",
            "transfer",
            "--type",
            "KEG50",
            "--from",
            "ACME",
            "--to",
            "BETA",
            "--serial",
            "K-1",
        )
        == 0
    )
    assert "transfer  1 x KEG50" in capsys.readouterr().out
    assert run(ready, "containers", "list", "--holder", "BETA") == 0
    assert "K-1" in capsys.readouterr().out


def test_damage_release_and_scrap(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(
        ready,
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
    )
    capsys.readouterr()
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "movements",
            "damage",
            "--type",
            "KEG50",
            "--party",
            "ACME",
            "--serial",
            "K-1",
        )
        == 0
    )
    assert "damage  1 x KEG50" in capsys.readouterr().out
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "movements",
            "release",
            "--type",
            "KEG50",
            "--serial",
            "K-1",
        )
        == 0
    )
    assert "release  1 x KEG50" in capsys.readouterr().out
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "movements",
            "scrap",
            "--type",
            "KEG50",
            "--serial",
            "K-1",
        )
        == 0
    )
    assert "scrap  1 x KEG50" in capsys.readouterr().out
    assert run(ready, "containers", "show", "K-1") == 0
    assert "state      scrapped" in capsys.readouterr().out


def test_damage_with_a_quantity_is_unusable(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "movements",
            "damage",
            "--type",
            "KEG50",
            "--serial",
            "K-1",
            "--quantity",
            "1",
        )
        == 2
    )
    assert "input.quantity_on_serial_type" in capsys.readouterr().err


def test_loss_through_the_cli(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(
        ready,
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
    )
    capsys.readouterr()
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "movements",
            "loss",
            "--type",
            "KEG50",
            "--party",
            "ACME",
            "--serial",
            "K-1",
        )
        == 0
    )
    assert "loss  1 x KEG50" in capsys.readouterr().out
    assert run(ready, "containers", "show", "K-1") == 0
    assert "state      lost" in capsys.readouterr().out


def test_a_container_note_travels_with_the_container(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The dent in the lid is known in the yard, not in the serial number."""
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "containers",
            "register",
            "K-9",
            "--type",
            "KEG50",
            "--note",
            "lid replaced in March",
        )
        == 0
    )
    capsys.readouterr()
    assert run(ready, "--json", "containers", "show", "K-9") == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["container"]["note"] == "lid replaced in March"
    assert run(ready, "containers", "show", "K-9") == 0
    assert "note       lid replaced in March" in capsys.readouterr().out


def test_the_container_list_can_be_written_to_a_spreadsheet(
    ready: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "containers.csv"
    assert run(ready, "containers", "list", "--out", str(target)) == 0
    capsys.readouterr()
    assert target.read_text().splitlines()[0] == "serial,state,holder,acquired,note"
