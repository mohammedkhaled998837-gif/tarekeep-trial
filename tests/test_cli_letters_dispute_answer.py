"""The page that answers a customer's query on a statement."""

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
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> tuple[Path, str]:
    """A statement issued, then queried, then answered."""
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
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-11-01")
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "GOOD",
            "--type",
            "CRATE",
            "--quantity",
            "8",
            "--on",
            "2026-11-05",
        )
        == 0
    )
    assert (
        run(
            db,
            "statements",
            "generate",
            "--party",
            "GOOD",
            "--from",
            "2026-11-01",
            "--to",
            "2026-11-30",
        )
        == 0
    )
    capsys.readouterr()
    assert run(db, "--json", "statements", "list", "--party", "GOOD") == 0
    statement = json.loads(capsys.readouterr().out)["statements"][0]["id"]
    assert run(db, "statements", "dispute", statement, "--reason", "we returned four crates") == 0
    capsys.readouterr()
    assert run(db, "--json", "statements", "disputes") == 0
    dispute = json.loads(capsys.readouterr().out)["disputes"][0]["id"]
    assert (
        run(
            db,
            "statements",
            "resolve",
            dispute,
            "--upheld",
            "--note",
            "the return was entered a day late",
        )
        == 0
    )
    capsys.readouterr()
    return db, dispute


def test_the_query_and_the_answer_are_written(
    depot: tuple[Path, str], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db, dispute = depot
    target = tmp_path / "answer.html"
    assert (
        run(db, "--json", "letters", "dispute-answer", "--dispute", dispute, "--out", str(target))
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["party"] == "GOOD"
    assert reading["resolved"] is True
    page = target.read_text(encoding="utf-8")
    assert "we returned four crates" in page
    assert "the return was entered a day late" in page
    assert "40.00" in page


def test_a_query_that_does_not_exist_is_refused(
    depot: tuple[Path, str], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db, _ = depot
    assert (
        run(
            db,
            "letters",
            "dispute-answer",
            "--dispute",
            "dsp-999999",
            "--out",
            str(tmp_path / "none.html"),
        )
        != 0
    )
    assert "no dispute matches" in capsys.readouterr().err
