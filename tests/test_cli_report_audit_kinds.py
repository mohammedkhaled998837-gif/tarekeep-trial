"""What kinds of change a period was made of."""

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
    """A period of trading: one intake, two issues."""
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
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    for day in ("2026-12-05", "2026-12-06"):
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
                day,
            )
            == 0
        )
    capsys.readouterr()
    return db


def test_the_busiest_kind_is_read_first(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "audit-kinds", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert next(row["action"] for row in reading["kinds"]) == "movement.issue"
    assert reading["kinds"][0]["changes"] == 2
    assert {row["action"] for row in reading["kinds"]} >= {
        "movement.issue",
        "movement.intake",
    }


def test_a_stretch_with_nothing_recorded_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "audit-kinds", "--since", "2026-11-01", "--until", "2026-11-30") == 0
    )
    assert "nothing was recorded" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "kinds.csv"
    assert (
        run(
            depot, "--json", "reports", "audit-kinds", "--since", "2026-12-01", "--out", str(target)
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") >= 3
