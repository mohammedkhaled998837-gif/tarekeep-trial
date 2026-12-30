"""How long containers stay out, by type."""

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
def depot(tmp_path: Path) -> Path:
    """Ten crates out for ten days and back, five still out since September."""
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
    assert run(db, "parties", "add", "ACME", "Acme Bakeries") == 0
    assert (
        run_at(
            db,
            "2026-09-20T09:00:00+00:00",
            "movements",
            "intake",
            "--type",
            "CRATE",
            "--quantity",
            "100",
            "--on",
            "2026-09-20",
        )
        == 0
    )
    assert (
        run_at(
            db,
            "2026-12-01T09:00:00+00:00",
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "ACME",
            "--quantity",
            "10",
            "--on",
            "2026-12-01",
        )
        == 0
    )
    assert (
        run_at(
            db,
            "2026-12-11T09:00:00+00:00",
            "movements",
            "return",
            "--type",
            "CRATE",
            "--party",
            "ACME",
            "--quantity",
            "10",
            "--on",
            "2026-12-11",
        )
        == 0
    )
    assert (
        run_at(
            db,
            "2026-09-21T09:00:00+00:00",
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "ACME",
            "--quantity",
            "5",
            "--on",
            "2026-09-21",
        )
        == 0
    )
    return db


def test_the_average_turnaround_is_read_per_type(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "turn-time",
            "--since",
            "2026-12-01",
            "--until",
            "2026-12-27",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    row = reading["types"][0]
    assert row["type"] == "CRATE"
    assert row["returned"] == 1
    assert row["average_days"] == 10
    assert row["longest_days"] == 10


def test_what_is_still_out_is_read_with_its_age(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "turn-time",
            "--since",
            "2026-12-01",
            "--until",
            "2026-12-27",
        )
        == 0
    )
    row = json.loads(capsys.readouterr().out)["types"][0]
    assert row["still_out"] == 1
    assert row["oldest_days"] == 97


def test_a_period_with_nothing_in_it_says_so(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "turn-time",
            "--since",
            "2026-10-01",
            "--until",
            "2026-10-02",
        )
        == 0
    )
    row = json.loads(capsys.readouterr().out)["types"][0]
    assert row["returned"] == 0
    assert row["average_days"] == 0
    assert row["still_out"] == 1


def test_the_rows_can_be_written_out(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "turn.csv"
    assert (
        run(
            depot,
            "reports",
            "turn-time",
            "--since",
            "2026-12-01",
            "--until",
            "2026-12-27",
            "--out",
            str(target),
        )
        == 0
    )
    assert "wrote 1 row(s)" in capsys.readouterr().out
    assert target.read_text(encoding="utf-8").splitlines()[1].startswith("CRATE,")


def test_the_days_cannot_run_backwards(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "turn-time", "--since", "2026-12-27", "--until", "2026-12-01") != 0
    assert "since is after until" in capsys.readouterr().err
