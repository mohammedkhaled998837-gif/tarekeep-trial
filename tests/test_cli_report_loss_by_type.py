"""What left the pool, by container type."""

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
    """Crates lost, trays scrapped after inspection."""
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
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    assert (
        run(db, "movements", "intake", "--type", "TRAY", "--quantity", "40", "--on", "2026-12-01")
        == 0
    )
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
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
            "10",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "loss",
            "--party",
            "GOOD",
            "--type",
            "CRATE",
            "--quantity",
            "3",
            "--on",
            "2026-12-05",
        )
        == 0
    )
    assert (
        run(db, "movements", "damage", "--type", "CRATE", "--quantity", "2", "--on", "2026-12-06")
        == 0
    )
    assert (
        run(db, "movements", "damage", "--type", "TRAY", "--quantity", "4", "--on", "2026-12-07")
        == 0
    )
    assert (
        run(db, "movements", "scrap", "--type", "TRAY", "--quantity", "4", "--on", "2026-12-08")
        == 0
    )
    capsys.readouterr()
    return db


def test_the_worst_type_is_read_first(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "loss-by-type", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["type"] for row in reading["types"]] == ["TRAY", "CRATE"]
    assert reading["types"][0]["damaged"] == 4
    assert reading["types"][0]["scrapped"] == 4
    assert reading["types"][0]["total"] == 8
    assert reading["types"][1]["lost"] == 3
    assert reading["types"][1]["total"] == 5
    assert reading["total"] == 13


def test_a_quiet_stretch_reads_empty(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "reports", "loss-by-type", "--since", "2026-11-01", "--until", "2026-11-30") == 0
    )
    assert "nothing left the pool" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "losses.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "loss-by-type",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
