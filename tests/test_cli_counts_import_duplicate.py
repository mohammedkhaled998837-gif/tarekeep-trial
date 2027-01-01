"""A count sheet that names the same type twice is refused, not overwritten.

The sheet is filled in on paper and typed back in one go. When a type appears on two lines,
the second figure is not a correction: it is the operator mistyping a sheet, and taking the
last one silently posts a count nobody counted.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-03-20T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> tuple[Path, str]:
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
    assert run(db, "counts", "open", "--type", "CRATE") == 0
    capsys.readouterr()
    listed = entrypoint(["--db", str(db), "--at", AT, "--json", "counts", "list"])
    assert listed == 0
    session = json.loads(capsys.readouterr().out)["sessions"][0]["id"]
    return db, session


def test_a_type_on_two_lines_is_refused(
    depot: tuple[Path, str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db, session = depot
    sheet = tmp_path / "sheet.csv"
    sheet.write_text("type,counted\nCRATE,45\nCRATE,40\n", encoding="utf-8")
    assert run(db, "counts", "import", session, str(sheet)) == 1
    out = capsys.readouterr()
    assert "count.duplicate_type" in out.out + out.err
    assert run(db, "--json", "counts", "show", session) == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["session"]["lines"][0]["counted_quantity"] is None
    sheet.write_text("type,counted\nCRATE,45\n", encoding="utf-8")
    assert run(db, "counts", "import", session, str(sheet)) == 0
    capsys.readouterr()
    assert run(db, "--json", "counts", "show", session) == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["session"]["lines"][0]["counted_quantity"] == 45
