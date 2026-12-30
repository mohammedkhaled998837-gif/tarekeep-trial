"""How the statement disputes were decided."""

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
    """Two disputes: one upheld, one rejected."""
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
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    assert run(db, "parties", "add", "SLOW", "Slow Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-11-01")
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "GOOD",
            "--type",
            "CRATE",
            "--quantity",
            "4",
            "--on",
            "2026-11-05",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "SLOW",
            "--type",
            "CRATE",
            "--quantity",
            "6",
            "--on",
            "2026-11-06",
        )
        == 0
    )
    for party in ("GOOD", "SLOW"):
        assert (
            run(
                db,
                "statements",
                "generate",
                "--party",
                party,
                "--from",
                "2026-11-01",
                "--to",
                "2026-11-30",
            )
            == 0
        )
    capsys.readouterr()
    assert run(db, "--json", "statements", "list", "--party", "GOOD") == 0
    good = json.loads(capsys.readouterr().out)["statements"][0]["id"]
    assert run(db, "--json", "statements", "list", "--party", "SLOW") == 0
    slow = json.loads(capsys.readouterr().out)["statements"][0]["id"]
    assert run(db, "statements", "dispute", good, "--reason", "two crates were ours") == 0
    assert run(db, "statements", "dispute", slow, "--reason", "the rate changed") == 0
    capsys.readouterr()
    assert run(db, "--json", "statements", "disputes") == 0
    open_disputes = json.loads(capsys.readouterr().out)["disputes"]
    first = open_disputes[0]["id"]
    second = open_disputes[1]["id"]
    assert run(db, "statements", "resolve", first, "--upheld", "--note", "crates came back") == 0
    assert run(db, "statements", "resolve", second, "--rejected", "--note", "rate was agreed") == 0
    capsys.readouterr()
    return db


def test_each_outcome_carries_its_money(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "dispute-outcomes", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["decided"] == 2
    assert [row["outcome"] for row in reading["outcomes"]] == ["upheld", "rejected"]
    assert reading["outcomes"][0]["disputes"] == 1
    assert reading["value_cents"] == 5000


def test_a_stretch_with_no_decisions_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "dispute-outcomes", "--since", "2026-11-01", "--until", "2026-11-30")
        == 0
    )
    assert "no dispute was decided" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "outcomes.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "dispute-outcomes",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
