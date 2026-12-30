"""How much damage a type takes for every hundred sent out."""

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
    """Crates issued in tens and damaged twice; trays issued once and untouched."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    for code, name in (("CRATE", "Bakery crate"), ("TRAY", "Bakery tray")):
        assert (
            run(
                db,
                "types",
                "add",
                code,
                name,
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
    for code, quantity in (("CRATE", "100"), ("TRAY", "100")):
        assert (
            run(
                db,
                "movements",
                "intake",
                "--type",
                code,
                "--quantity",
                quantity,
                "--on",
                "2026-12-01",
            )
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
            "20",
            "--on",
            "2026-12-02",
        )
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
            "TRAY",
            "--quantity",
            "40",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    assert (
        run(db, "movements", "damage", "--type", "CRATE", "--quantity", "2", "--on", "2026-12-05")
        == 0
    )
    capsys.readouterr()
    return db


def test_the_rate_is_damage_against_issues(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "damage-rate", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["type"] for row in reading["types"]] == ["CRATE", "TRAY"]
    assert reading["types"][0]["per_hundred"] == 10.0
    assert reading["types"][1]["per_hundred"] == 0.0
    assert reading["issued"] == 60
    assert reading["damaged"] == 2


def test_a_stretch_with_no_issue_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "damage-rate", "--since", "2026-11-01", "--until", "2026-11-30") == 0
    )
    assert "nothing was issued" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "damage.csv"
    assert (
        run(
            depot, "--json", "reports", "damage-rate", "--since", "2026-12-01", "--out", str(target)
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
