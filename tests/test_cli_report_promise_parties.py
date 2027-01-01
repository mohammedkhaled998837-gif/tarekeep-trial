"""Who keeps their promises and who does not."""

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
    """One customer who collected their promise, one who did not come."""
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
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    assert (
        run_at(
            db,
            "2026-12-15T09:00:00+00:00",
            "reservations",
            "add",
            "GOOD",
            "CRATE",
            "--quantity",
            "4",
            "--pickup",
            "2026-12-20",
            "--hold-until",
            "2026-12-30",
        )
        == 0
    )
    assert (
        run_at(
            db,
            "2026-12-15T09:00:00+00:00",
            "reservations",
            "add",
            "SLOW",
            "CRATE",
            "--quantity",
            "6",
            "--pickup",
            "2026-12-21",
            "--hold-until",
            "2026-12-30",
        )
        == 0
    )
    capsys.readouterr()
    assert run(db, "--json", "reservations", "list", "--party", "GOOD") == 0
    good = json.loads(capsys.readouterr().out)["reservations"][0]["id"]
    assert (
        run(db, "movements", "issue", "--party", "GOOD", "--type", "CRATE", "--quantity", "4") == 0
    )
    assert run(db, "reservations", "fulfil", good) == 0
    capsys.readouterr()
    assert run(db, "--json", "reservations", "list", "--party", "SLOW") == 0
    slow = json.loads(capsys.readouterr().out)["reservations"][0]["id"]
    assert run(db, "reservations", "cancel", slow, "--reason", "never came") == 0
    capsys.readouterr()
    return db


def test_each_customer_reads_with_their_record(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "promise-parties",
            "--since",
            "2026-12-19",
            "--until",
            "2026-12-23",
        )
        == 0
    )
    rows = json.loads(capsys.readouterr().out)["parties"]
    by_party = {row["party"]: row for row in rows}
    assert by_party["GOOD"]["kept"] == 1
    assert by_party["GOOD"]["share_kept"] == 1.0
    assert by_party["SLOW"]["kept"] == 0
    assert by_party["SLOW"]["dropped"] == 1
    assert rows[0]["party"] == "SLOW"


def test_a_period_with_no_promises_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "promise-parties", "--since", "2026-11-01", "--until", "2026-11-30")
        == 0
    )
    assert "no promise was made" in capsys.readouterr().out


def test_the_rows_can_be_written_out(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "promises.csv"
    assert (
        run(
            depot,
            "reports",
            "promise-parties",
            "--since",
            "2026-12-19",
            "--until",
            "2026-12-23",
            "--out",
            str(target),
        )
        == 0
    )
    assert "wrote 2 row(s)" in capsys.readouterr().out
    assert target.read_text(encoding="utf-8").splitlines()[1].startswith("SLOW,")
