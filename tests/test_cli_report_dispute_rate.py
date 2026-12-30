"""How often a customer argues with their statement."""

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
    """One customer with a single disputed statement, one never arguing."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert (
        run(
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
    assert run(db, "parties", "add", "ANGRY", "Angry Bakery") == 0
    assert run(db, "parties", "add", "CALM", "Calm Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-11-01")
        == 0
    )
    for party in ("ANGRY", "CALM"):
        assert (
            run(
                db,
                "movements",
                "issue",
                "--party",
                party,
                "--type",
                "CRATE",
                "--quantity",
                "4",
                "--on",
                "2026-11-05",
            )
            == 0
        )
    capsys.readouterr()
    assert (
        run(
            db, "--json", "statements", "generate-all", "--from", "2026-11-01", "--to", "2026-11-30"
        )
        == 0
    )
    capsys.readouterr()
    assert run(db, "--json", "statements", "list", "--party", "ANGRY") == 0
    statement = json.loads(capsys.readouterr().out)["statements"][0]["id"]
    assert run(db, "statements", "dispute", statement, "--reason", "two crates were ours") == 0
    capsys.readouterr()
    return db


def test_the_arguing_customer_is_read_first(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "dispute-rate", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in reading["parties"]] == ["ANGRY", "CALM"]
    assert reading["parties"][0]["percent"] == 100.0
    assert reading["parties"][1]["disputed"] == 0
    assert reading["statements"] == 2
    assert reading["disputed"] == 1


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "rate.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "dispute-rate",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
