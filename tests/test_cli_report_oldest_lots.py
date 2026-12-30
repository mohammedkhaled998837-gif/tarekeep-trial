"""The deposit lots that have been out with customers the longest."""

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
    """Two lots out: one from October, one from December."""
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
    assert run(db, "parties", "add", "OLD", "Old Bakery") == 0
    assert run(db, "parties", "add", "NEW", "New Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-10-01")
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "OLD",
            "--type",
            "CRATE",
            "--quantity",
            "4",
            "--on",
            "2026-10-05",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "NEW",
            "--type",
            "CRATE",
            "--quantity",
            "6",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "return",
            "--party",
            "OLD",
            "--type",
            "CRATE",
            "--quantity",
            "1",
            "--on",
            "2026-12-01",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_lot_out_longest_is_read_first(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "oldest-lots") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 2
    assert [lot["party"] for lot in reading["lots"]] == ["OLD", "NEW"]
    assert reading["lots"][0]["days"] == 83
    assert reading["lots"][0]["quantity"] == 3
    assert reading["lots"][0]["value_cents"] == 1500
    assert reading["value_cents"] == 4500


def test_a_threshold_keeps_only_the_stale_lots(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "oldest-lots", "--over-days", "30") == 0
    assert [lot["party"] for lot in json.loads(capsys.readouterr().out)["lots"]] == ["OLD"]


def test_one_party_narrows_the_read(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "oldest-lots", "--party", "NEW") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [lot["party"] for lot in reading["lots"]] == ["NEW"]
    assert reading["lots"][0]["days"] == 7


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "lots.csv"
    assert run(depot, "--json", "reports", "oldest-lots", "--out", str(target)) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3


def test_a_past_day_reads_the_lots_as_they_stood(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A return entered later must not change what a past day said was still out."""
    assert run(depot, "--json", "reports", "oldest-lots") == 0
    today = {lot["party"]: lot["quantity"] for lot in json.loads(capsys.readouterr().out)["lots"]}
    assert today["OLD"] == 3
    assert run(depot, "--json", "reports", "oldest-lots", "--as-of", "2026-11-30") == 0
    then = {lot["party"]: lot["quantity"] for lot in json.loads(capsys.readouterr().out)["lots"]}
    assert then["OLD"] == 4, "both returns were entered later than the day being read"
    assert "NEW" not in then, "the December lot had not gone out on that day"
