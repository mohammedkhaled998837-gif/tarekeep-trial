"""What the posted counts found, container type by container type."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"
COUNTER = "Omar Said"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


def count_as(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", COUNTER, *args])


def session_id(capsys: pytest.CaptureFixture[str], db: Path) -> str:
    """Open a count of both types and read the session id it printed."""
    assert count_as(db, "counts", "open", "--type", "CRATE", "--type", "TRAY") == 0
    return capsys.readouterr().out.split()[1]


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """One posted count that came up short on crates and long on trays."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert run(db, "actors", "add", COUNTER, "--role", "supervisor") == 0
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
    assert (
        run(
            db,
            "types",
            "add",
            "TRAY",
            "Bakery tray",
            "--tracking",
            "pooled",
            "--deposit",
            "2.00",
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
        run(db, "movements", "intake", "--type", "TRAY", "--quantity", "50", "--on", "2026-12-01")
        == 0
    )
    capsys.readouterr()
    session = session_id(capsys, db)
    assert count_as(db, "counts", "record", session, "--type", "CRATE", "--counted", "97") == 0
    assert count_as(db, "counts", "record", session, "--type", "TRAY", "--counted", "53") == 0
    assert count_as(db, "counts", "close", session) == 0
    assert run(db, "counts", "post", session, "--on", "2026-12-20") == 0
    capsys.readouterr()
    return db


def test_each_type_carries_its_own_variance(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "count-variance", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["type"] for row in reading["types"]] == ["CRATE", "TRAY"]
    assert reading["types"][0]["variance"] == -3
    assert reading["types"][1]["variance"] == 3
    assert reading["variance"] == 0


def test_a_stretch_with_no_posted_count_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "count-variance", "--since", "2026-11-01", "--until", "2026-11-30")
        == 0
    )
    assert "no count was posted" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "variance.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "count-variance",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
