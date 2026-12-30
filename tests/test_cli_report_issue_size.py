"""How big a handful each customer takes at a time."""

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
    """One customer taking twenty at a time, one taking two."""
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
    assert run(db, "parties", "add", "BIG", "Big Bakery") == 0
    assert run(db, "parties", "add", "SMALL", "Small Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "BIG",
            "--type",
            "CRATE",
            "--quantity",
            "20",
            "--on",
            "2026-12-05",
        )
        == 0
    )
    for day in ("2026-12-06", "2026-12-07"):
        assert (
            run(
                db,
                "movements",
                "issue",
                "--party",
                "SMALL",
                "--type",
                "CRATE",
                "--quantity",
                "2",
                "--on",
                day,
            )
            == 0
        )
    capsys.readouterr()
    return db


def test_the_biggest_handful_is_read_first(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "issue-size", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in reading["parties"]] == ["BIG", "SMALL"]
    assert reading["parties"][0]["average"] == 20.0
    assert reading["parties"][1]["average"] == 2.0
    assert reading["parties"][1]["issues"] == 2


def test_a_stretch_with_no_issue_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "issue-size", "--since", "2026-11-01", "--until", "2026-11-30") == 0
    )
    assert "nothing was issued" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "sizes.csv"
    assert (
        run(depot, "--json", "reports", "issue-size", "--since", "2026-12-01", "--out", str(target))
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
