"""A customer's own history, in lines a counter can read."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


@pytest.fixture
def depot(tmp_path: Path) -> Path:
    """One customer with nothing changed on it yet."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert run(db, "parties", "add", "ACME", "Acme Bakeries") == 0
    return db


def test_a_new_customer_reads_as_its_own_creation(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "parties", "history", "ACME") == 0
    changes = json.loads(capsys.readouterr().out)["changes"]
    assert [row["action"] for row in changes] == ["party.create"]
    assert changes[0]["change"] == "name Acme Bakeries"


def test_a_changed_number_reads_as_one_line(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "contact", "ACME", "--phone", "0100") == 0
    capsys.readouterr()
    assert run(depot, "parties", "contact", "ACME", "--phone", "0111") == 0
    capsys.readouterr()
    assert run(depot, "--json", "parties", "history", "ACME") == 0
    changes = json.loads(capsys.readouterr().out)["changes"]
    assert changes[0]["change"] == "phone 0100 -> 0111"
    assert changes[0]["actor"] == SIGNER
    assert changes[0]["action"] == "party.contact"


def test_a_cap_reads_as_money_and_not_as_cents(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "limit", "ACME", "--deposit-limit", "500.00") == 0
    capsys.readouterr()
    assert run(depot, "parties", "limit", "ACME", "--deposit-limit", "1000.00") == 0
    capsys.readouterr()
    assert run(depot, "--json", "parties", "history", "ACME") == 0
    changes = json.loads(capsys.readouterr().out)["changes"]
    assert changes[0]["change"] == "cap 500.00 -> 1000.00"


def test_the_newest_change_comes_first(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "parties", "rename", "ACME", "Acme Bakeries Ltd") == 0
    assert run(depot, "parties", "contact", "ACME", "--email", "a@b.example") == 0
    capsys.readouterr()
    assert run(depot, "--json", "parties", "history", "ACME") == 0
    changes = json.loads(capsys.readouterr().out)["changes"]
    assert changes[0]["action"] == "party.contact"


def test_the_history_can_be_written_out(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert run(depot, "parties", "contact", "ACME", "--phone", "0100") == 0
    capsys.readouterr()
    target = tmp_path / "history.csv"
    assert run(depot, "parties", "history", "ACME", "--out", str(target)) == 0
    assert "wrote 2 row(s)" in capsys.readouterr().out
    assert "party.contact" in target.read_text(encoding="utf-8")


def test_a_limit_below_one_is_refused(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "parties", "history", "ACME", "--limit", "0") != 0
    assert "at least 1" in capsys.readouterr().err
