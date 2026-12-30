"""The receipt for one deposit payment."""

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
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """A customer who paid twenty pounds in."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    assert (
        run(
            db,
            "parties",
            "settle",
            "GOOD",
            "--amount",
            "20.00",
            "--collected",
            "--on",
            "2026-12-02",
            "--reference",
            "RCPT-9",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_receipt_states_the_payment(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "parties", "settlements", "GOOD") == 0
    settlement = json.loads(capsys.readouterr().out)["settlements"][0]["id"]
    target = depot.parent / "receipt.html"
    assert run(depot, "--json", "letters", "receipt", settlement, "--out", str(target)) == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["amount_cents"] == 2000
    assert reading["party"] == "GOOD"
    body = target.read_text(encoding="utf-8")
    assert "Deposit receipt" in body
    assert "20.00" in body
    assert "RCPT-9" in body
