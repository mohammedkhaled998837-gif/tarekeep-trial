"""How long a customer waits for an answer on a statement."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


def run_at(db: Path, at: str, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", at, "--actor", SIGNER, *args])


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """One dispute raised in November and answered six days later."""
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
            "statements",
            "generate",
            "--party",
            "GOOD",
            "--from",
            "2026-11-01",
            "--to",
            "2026-11-30",
        )
        == 0
    )
    capsys.readouterr()
    assert run(db, "--json", "statements", "list", "--party", "GOOD") == 0
    statement = json.loads(capsys.readouterr().out)["statements"][0]["id"]
    assert (
        run_at(
            db,
            "2026-12-01T09:00:00+00:00",
            "statements",
            "dispute",
            statement,
            "--reason",
            "two crates were ours",
        )
        == 0
    )
    capsys.readouterr()
    assert run(db, "--json", "statements", "disputes") == 0
    dispute = json.loads(capsys.readouterr().out)["disputes"][0]["id"]
    assert (
        run_at(
            db,
            "2026-12-07T09:00:00+00:00",
            "statements",
            "resolve",
            dispute,
            "--upheld",
            "--note",
            "they were right",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_wait_is_read_per_customer(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "dispute-turnaround", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["decided"] == 1
    assert reading["parties"][0]["party"] == "GOOD"
    assert reading["parties"][0]["average_days"] == 6.0


def test_a_stretch_with_no_decision_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot, "reports", "dispute-turnaround", "--since", "2026-11-01", "--until", "2026-11-30"
        )
        == 0
    )
    assert "no dispute was decided" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "turnaround.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "dispute-turnaround",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2
