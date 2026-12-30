"""The exit-status contract, one case per kind of failure.

``1`` means the answer is negative or partial, ``2`` means the input or the
environment could not be used. A caller scripts against those two numbers, so
each case here names what it expects and why.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"
OPERATOR = "Rami Halim"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, *args])


@pytest.fixture
def ready(tmp_path: Path) -> Path:
    """A ledger with one actor, one party, one type and one registered container."""
    ledger = tmp_path / "ledger.sqlite"
    assert run(ledger, "actors", "add", SIGNER, "--role", "supervisor") == 0
    assert run(ledger, "--actor", SIGNER, "actors", "add", OPERATOR, "--role", "operator") == 0
    assert run(ledger, "--actor", SIGNER, "parties", "add", "ACME", "Acme") == 0
    assert (
        run(
            ledger,
            "--actor",
            SIGNER,
            "types",
            "add",
            "KEG50",
            "Keg",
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
    return ledger


def test_a_reference_that_does_not_resolve_is_unusable(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert run(ready, "parties", "show", "NOPE") == 2
    assert "party.unknown" in capsys.readouterr().err
    assert run(ready, "types", "show", "NOPE") == 2
    assert "type.unknown" in capsys.readouterr().err
    assert run(ready, "containers", "show", "NOPE") == 2
    assert "container.unknown" in capsys.readouterr().err


def test_a_missing_file_is_unusable(
    ready: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    absent = str(tmp_path / "absent.csv")
    assert run(ready, "--actor", SIGNER, "ledger", "import-parties", absent) == 2
    assert "import.missing_file" in capsys.readouterr().err


def test_a_file_without_the_columns_is_unusable(
    ready: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "parties.csv"
    source.write_text("name\nAcme\n", encoding="utf-8")
    capsys.readouterr()
    assert run(ready, "--actor", SIGNER, "ledger", "import-parties", str(source)) == 2
    captured = capsys.readouterr()
    assert "import.missing_columns" in captured.err


def test_a_role_that_may_not_act_is_a_negative_answer(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert (
        run(
            ready,
            "--actor",
            OPERATOR,
            "parties",
            "add",
            "BETA",
            "Beta",
        )
        == 1
    )
    assert "actor.not_permitted" in capsys.readouterr().err


def test_a_duplicate_serial_is_a_conflict(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    assert (
        run(
            ready,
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
        == 2
    )
    assert "container.duplicate_serial" in capsys.readouterr().err


def test_a_movement_that_breaks_a_rule_is_a_negative_answer(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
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
            "--on",
            "2026-01-05",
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
            "KEG50",
            "--party",
            "ACME",
            "--serial",
            "K-1",
            "--on",
            "2026-01-06",
        )
        == 1
    )
    assert "container.not_available" in capsys.readouterr().err


def test_a_bad_date_is_unusable(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    assert run(ready, "--actor", SIGNER, "movements", "list", "--since", "not-a-date") == 2
    assert "input" in capsys.readouterr().err


def test_an_unknown_option_is_unusable(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    assert run(ready, "parties", "list", "--nope") == 2
    assert "usage refused" in capsys.readouterr().err


def test_a_closed_period_refuses_a_write(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "periods",
            "close",
            "--from",
            "2026-01-01",
            "--to",
            "2026-01-31",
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
            "KEG50",
            "--party",
            "ACME",
            "--serial",
            "K-1",
            "--on",
            "2026-01-05",
        )
        == 1
    )
    assert "period.closed" in capsys.readouterr().err


def test_a_statement_that_does_not_exist_is_unusable(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert run(ready, "statements", "show", "stm-000404") == 2
    assert "statement.unknown" in capsys.readouterr().err


def test_a_ledger_that_cannot_be_opened_is_unusable(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A directory where the file should be is an environment problem, not a no."""
    blocked = tmp_path / "not-a-file"
    blocked.mkdir()
    assert run(blocked, "db", "status") == 2
    assert "store" in capsys.readouterr().err
