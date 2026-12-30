"""The statement handovers, read across the whole depot."""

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
    """One customer with a December statement issued and handed over."""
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
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "50", "--on", "2026-12-01")
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "ACME",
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
            "statements",
            "generate",
            "--party",
            "ACME",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()
    assert run(db, "--json", "statements", "list", "--party", "ACME") == 0
    statement = json.loads(capsys.readouterr().out)["statements"][0]["id"]
    assert (
        run(
            db,
            "statements",
            "deliver",
            statement,
            "--method",
            "emailed",
            "--on",
            "2026-12-22",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_handover_log_reads_the_days_asked_for(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "handovers",
            "--since",
            "2026-12-21",
            "--until",
            "2026-12-23",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 1
    assert reading["deliveries"][0]["method"] == "emailed"
    assert reading["deliveries"][0]["party"] == "ACME"


def test_a_handover_outside_the_days_is_not_read(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "reports", "handovers", "--since", "2026-12-01", "--until", "2026-12-05") == 0
    assert "nothing was handed over" in capsys.readouterr().out


def test_the_log_can_be_written_out(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "handovers.csv"
    assert (
        run(
            depot,
            "reports",
            "handovers",
            "--since",
            "2026-12-21",
            "--until",
            "2026-12-23",
            "--out",
            str(target),
        )
        == 0
    )
    assert "wrote 1 row(s)" in capsys.readouterr().out
    assert target.read_text(encoding="utf-8").splitlines()[1].startswith("2026-12-22,ACME,")


def test_the_days_cannot_run_backwards(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "handovers", "--since", "2026-12-23", "--until", "2026-12-19") != 0
    assert "since is after until" in capsys.readouterr().err
