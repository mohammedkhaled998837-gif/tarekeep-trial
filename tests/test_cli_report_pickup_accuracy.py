"""Whether the crates left on the day the customer promised."""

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
    """One customer who collected on the day, one three days late."""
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
    assert run(db, "parties", "add", "ONTIME", "On Time Bakery") == 0
    assert run(db, "parties", "add", "LATE", "Late Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    capsys.readouterr()
    created: dict[str, str] = {}
    for party in ("ONTIME", "LATE"):
        assert (
            run_at(
                db,
                "2026-12-15T09:00:00+00:00",
                "reservations",
                "add",
                party,
                "CRATE",
                "--quantity",
                "4",
                "--pickup",
                "2026-12-20",
                "--hold-until",
                "2026-12-24",
            )
            == 0
        )
        created[party] = capsys.readouterr().out.split()[0]
    assert (
        run_at(
            db,
            "2026-12-20T09:00:00+00:00",
            "movements",
            "issue",
            "--party",
            "ONTIME",
            "--type",
            "CRATE",
            "--quantity",
            "4",
        )
        == 0
    )
    assert run_at(db, "2026-12-20T09:00:00+00:00", "reservations", "fulfil", created["ONTIME"]) == 0
    assert (
        run_at(
            db,
            "2026-12-23T09:00:00+00:00",
            "movements",
            "issue",
            "--party",
            "LATE",
            "--type",
            "CRATE",
            "--quantity",
            "4",
        )
        == 0
    )
    assert run_at(db, "2026-12-23T09:00:00+00:00", "reservations", "fulfil", created["LATE"]) == 0
    capsys.readouterr()
    return db


def test_the_late_collector_is_read_first(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "pickup-accuracy", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in reading["parties"]] == ["LATE", "ONTIME"]
    assert reading["parties"][0]["late_days"] == 3
    assert reading["parties"][1]["share_on_time"] == 1.0
    assert reading["kept"] == 2
    assert reading["on_time"] == 1


def test_a_stretch_with_no_kept_promise_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "pickup-accuracy", "--since", "2026-11-01", "--until", "2026-11-30")
        == 0
    )
    assert "no promise was kept" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "accuracy.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "pickup-accuracy",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
