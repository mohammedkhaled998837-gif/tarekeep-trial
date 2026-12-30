"""The serials that have been in service longest."""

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
    """Two old serials still in service, one newer."""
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
            "serial",
            "--deposit",
            "5.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    for serial, acquired in (
        ("CR-1", "2024-01-10"),
        ("CR-2", "2025-06-01"),
        ("CR-3", "2026-12-01"),
    ):
        assert (
            run(db, "containers", "register", serial, "--type", "CRATE", "--acquired", acquired)
            == 0
        )
    capsys.readouterr()
    return db


def test_the_oldest_serial_is_read_first(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "container-age") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["serial"] for row in reading["serials"]] == ["CR-1", "CR-2", "CR-3"]
    assert reading["serials"][0]["days"] > 1000
    assert reading["serials"][0]["state"] == "available"


def test_a_threshold_keeps_the_old_ones(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "container-age", "--over-days", "500") == 0
    assert [row["serial"] for row in json.loads(capsys.readouterr().out)["serials"]] == [
        "CR-1",
        "CR-2",
    ]


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "age.csv"
    assert run(depot, "--json", "reports", "container-age", "--out", str(target)) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 4
