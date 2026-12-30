"""The numbers a delivery should have brought and did not."""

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
def depot(tmp_path: Path) -> Path:
    """A delivery of ten kegs where only eight went on the books."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert (
        run(
            db,
            "types",
            "add",
            "KEG",
            "Steel keg",
            "--tracking",
            "serial",
            "--deposit",
            "40.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    for serial in ("KEG-1001", "KEG-1002", "KEG-1005", "KEG-1006", "KEG-1007", "KEG-1008"):
        assert run(db, "containers", "register", serial, "--type", "KEG") == 0
    return db


def test_the_numbers_nobody_registered_are_listed(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "containers", "gaps", "KEG-", "--from", "1001", "--to", "1010") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["missing"] == ["KEG-1003", "KEG-1004", "KEG-1009", "KEG-1010"]
    assert reading["present"] == 6
    assert reading["expected"] == 10


def test_a_complete_range_reads_as_no_gap(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "containers", "gaps", "KEG-", "--from", "1001", "--to", "1002") == 0
    assert "0 of 2 number(s)" in capsys.readouterr().out


def test_the_padding_is_honoured(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "containers", "register", "K-0003", "--type", "KEG") == 0
    capsys.readouterr()
    assert (
        run(depot, "--json", "containers", "gaps", "K-", "--from", "1", "--to", "3", "--width", "4")
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["missing"] == ["K-0001", "K-0002"]


def test_a_range_that_runs_backwards_is_refused(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "containers", "gaps", "KEG-", "--from", "1010", "--to", "1001") != 0
    assert "ends before it starts" in capsys.readouterr().err


def test_a_range_wider_than_the_floor_needs_is_refused(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "containers", "gaps", "KEG-", "--from", "1", "--to", "5000") != 0
    assert "at most 2000" in capsys.readouterr().err
