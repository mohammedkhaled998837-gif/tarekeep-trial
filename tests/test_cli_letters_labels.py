"""The labels that go on the containers themselves."""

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
    """Two drums registered in December, one crate type that is not labelled here."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    for code, name, tracking in (
        ("DRUM", "Steel drum", "serial"),
        ("CRATE", "Bakery crate", "pooled"),
    ):
        assert (
            run(
                db,
                "types",
                "add",
                code,
                name,
                "--tracking",
                tracking,
                "--deposit",
                "5.00",
                "--from",
                "2026-01-01",
            )
            == 0
        )
    for serial in ("DR-1", "DR-2"):
        assert (
            run(db, "containers", "register", serial, "--type", "DRUM", "--acquired", "2026-12-02")
            == 0
        )
    capsys.readouterr()
    return db


def test_each_serial_gets_a_label(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "labels.html"
    assert (
        run(
            depot,
            "--json",
            "letters",
            "labels",
            "--type",
            "DRUM",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["labels"] == 2
    body = target.read_text(encoding="utf-8")
    assert "Container labels" in body
    assert "DR-1" in body
    assert "DR-2" in body


def test_a_stretch_with_no_registration_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = depot.parent / "none.html"
    assert (
        run(
            depot,
            "--json",
            "letters",
            "labels",
            "--type",
            "DRUM",
            "--since",
            "2026-11-01",
            "--until",
            "2026-11-30",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["labels"] == 0
    assert "No serial of this type was registered" in target.read_text(encoding="utf-8")
