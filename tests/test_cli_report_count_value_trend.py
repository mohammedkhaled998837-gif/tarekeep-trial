"""What the counts found, month after month, in money."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-03-20T09:00:00+00:00"
SIGNER = "Nadia Fouad"
OTHER = "Hassan Adel"


def run(db: Path, *args: str, signer: str = SIGNER) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", signer, *args])


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """A count in January three crates short, and a clean one in February."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert (
        entrypoint(
            ["--db", str(db), "--actor", SIGNER, "actors", "add", OTHER, "--role", "supervisor"]
        )
        == 0
    )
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
            "10.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "50", "--on", "2026-01-02")
        == 0
    )
    for counted, posted in (("47", "2026-01-11"), ("50", "2026-02-11")):
        assert run(db, "counts", "open", "--type", "CRATE") == 0
        capsys.readouterr()
        assert entrypoint(["--db", str(db), "--at", AT, "--json", "counts", "list"]) == 0
        session = json.loads(capsys.readouterr().out)["sessions"][0]["id"]
        assert run(db, "counts", "record", session, "--type", "CRATE", "--counted", counted) == 0
        assert run(db, "counts", "close", session) == 0
        assert (
            entrypoint(
                [
                    "--db",
                    str(db),
                    "--at",
                    f"{posted}T09:00:00+00:00",
                    "--actor",
                    OTHER,
                    "counts",
                    "post",
                    session,
                ]
            )
            == 0
        )
    capsys.readouterr()
    return db


def test_each_month_carries_what_its_counts_found(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "count-value-trend", "--months", "3") == 0
    reading = json.loads(capsys.readouterr().out)
    months = {point["month"]: point for point in reading["points"]}
    assert months["2026-01"]["lines"] == 1
    assert months["2026-01"]["short_cents"] == 3000
    assert months["2026-01"]["net_cents"] == -3000
    assert months["2026-02"]["lines"] == 1
    assert months["2026-02"]["long_cents"] == 3000


def test_the_worst_month_is_named(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "count-value-trend", "--months", "3") == 0
    assert "worst month: 2026-01 at -30.00" in capsys.readouterr().out
