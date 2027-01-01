"""Who keeps losing the depot's containers."""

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
    """One bakery losing crates, one shop with a single damaged tray."""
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
    for code, name in (("GOOD", "Good Bakery"), ("SPOT", "Corner Shop")):
        assert run(db, "parties", "add", code, name) == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    assert (
        run(db, "movements", "intake", "--type", "TRAY", "--quantity", "40", "--on", "2026-12-01")
        == 0
    )
    for code, kind, quantity, on in (
        ("GOOD", "issue", "20", "2026-12-02"),
        ("SPOT", "issue", "10", "2026-12-02"),
    ):
        type_code = "CRATE" if code == "GOOD" else "TRAY"
        assert (
            run(
                db,
                "movements",
                kind,
                "--party",
                code,
                "--type",
                type_code,
                "--quantity",
                quantity,
                "--on",
                on,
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
            "4",
            "--on",
            "2026-12-05",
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
            "2",
            "--on",
            "2026-12-12",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "damage",
            "--party",
            "SPOT",
            "--type",
            "TRAY",
            "--quantity",
            "1",
            "--on",
            "2026-12-09",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_worst_customer_is_read_first(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "loss-by-party", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["total"] == 6
    assert reading["parties"][1]["damaged"] == 1
    assert [item["party"] for item in reading["parties"]] == ["GOOD", "SPOT"]
    worst = reading["parties"][0]
    assert worst["lost"] == 6
    assert worst["entries"] == 2
    assert worst["total"] == 6


def test_a_stretch_with_no_loss_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "loss-by-party", "--since", "2026-11-01", "--until", "2026-11-30")
        == 0
    )
    assert "nothing left the pool" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "losses.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "loss-by-party",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
