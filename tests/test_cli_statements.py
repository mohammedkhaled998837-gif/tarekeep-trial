"""Statement commands through the entry point."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, *args])


@pytest.fixture
def ready(tmp_path: Path) -> Path:
    ledger = tmp_path / "ledger.sqlite"
    assert run(ledger, "actors", "add", SIGNER, "--role", "supervisor") == 0
    assert run(ledger, "--actor", SIGNER, "parties", "add", "acme", "Acme North") == 0
    assert (
        run(
            ledger,
            "--actor",
            SIGNER,
            "types",
            "add",
            "KEG50",
            "Fifty litre keg",
            "--deposit",
            "30.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    assert (
        run(
            ledger,
            "--actor",
            SIGNER,
            "containers",
            "register",
            "K-1",
            "--type",
            "KEG50",
            "--acquired",
            "2026-01-01",
        )
        == 0
    )
    assert (
        run(
            ledger,
            "--actor",
            SIGNER,
            "movements",
            "issue",
            "--type",
            "KEG50",
            "--party",
            "ACME",
            "--serial",
            "K-1",
            "--on",
            "2026-01-05",
        )
        == 0
    )
    return ledger


def test_generate_and_show_a_statement(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "statements",
            "generate",
            "--party",
            "ACME",
            "--from",
            "2026-01-01",
            "--to",
            "2026-01-31",
        )
        == 0
    )
    output = capsys.readouterr().out
    assert "statement   stm-000001" in output
    assert "issued      30.00" in output
    assert "closing     30.00" in output
    assert "issue  KEG50  1    30.00" in output


def test_statement_json_payload(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(
        ready,
        "--actor",
        SIGNER,
        "statements",
        "generate",
        "--party",
        "ACME",
        "--from",
        "2026-01-01",
        "--to",
        "2026-01-31",
    )
    capsys.readouterr()
    assert run(ready, "--json", "statements", "show", "stm-000001") == 0
    payload = json.loads(capsys.readouterr().out)
    statement = payload["statement"]
    assert statement["opening_value"] == "0.00"
    assert statement["closing_value_cents"] == 3000
    assert statement["lines"][0]["kind"] == "issue"


def test_overlapping_statement_is_a_negative_answer(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(
        ready,
        "--actor",
        SIGNER,
        "statements",
        "generate",
        "--party",
        "ACME",
        "--from",
        "2026-01-01",
        "--to",
        "2026-01-31",
    )
    capsys.readouterr()
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "statements",
            "generate",
            "--party",
            "ACME",
            "--from",
            "2026-01-15",
            "--to",
            "2026-02-15",
        )
        == 1
    )
    assert "statement.overlap" in capsys.readouterr().err


def test_statement_list_for_a_party(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(
        ready,
        "--actor",
        SIGNER,
        "statements",
        "generate",
        "--party",
        "ACME",
        "--from",
        "2026-01-01",
        "--to",
        "2026-01-31",
    )
    capsys.readouterr()
    assert run(ready, "statements", "list", "--party", "ACME") == 0
    listed = capsys.readouterr().out
    assert "stm-000001" in listed
    assert "30.00" in listed


def test_unknown_statement_is_unusable(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(ready, "statements", "show", "stm-000404") == 2
    assert "statement.unknown" in capsys.readouterr().err


def test_a_bad_period_date_is_unusable(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "statements",
            "generate",
            "--party",
            "ACME",
            "--from",
            "01/01/2026",
            "--to",
            "2026-01-31",
        )
        == 2
    )
    assert "input.invalid_date" in capsys.readouterr().err


def test_generate_all_command(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(ready, "--actor", SIGNER, "parties", "add", "beta", "Beta Foods") == 0
    capsys.readouterr()
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "statements",
            "generate-all",
            "--from",
            "2026-01-01",
            "--to",
            "2026-01-31",
        )
        == 0
    )
    output = capsys.readouterr().out
    assert "created  2" in output
    assert "skipped  0" in output
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "statements",
            "generate-all",
            "--from",
            "2026-01-01",
            "--to",
            "2026-01-31",
        )
        == 0
    )
    second = capsys.readouterr().out
    assert "created  0" in second
    assert "skipped  2" in second


def test_statement_export_writes_csv(
    ready: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(
        ready,
        "--actor",
        SIGNER,
        "statements",
        "generate",
        "--party",
        "ACME",
        "--from",
        "2026-01-01",
        "--to",
        "2026-01-31",
    )
    capsys.readouterr()
    out = tmp_path / "lines.csv"
    assert (
        run(
            ready,
            "statements",
            "export",
            "--from",
            "2026-01-01",
            "--to",
            "2026-01-31",
            "--out",
            str(out),
        )
        == 0
    )
    assert "wrote 1 line" in capsys.readouterr().out
    text = out.read_text(encoding="utf-8")
    assert (
        text.splitlines()[0]
        == "statement_id,party_code,occurred_on,kind,type_code,quantity,value_cents"
    )
    assert "stm-000001,ACME,2026-01-05,issue,KEG50,1,3000" in text


def test_a_correction_can_be_read_before_it_is_reissued(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Reissuing is a letter to a customer, so the figures get read first."""
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "statements",
            "generate",
            "--party",
            "ACME",
            "--from",
            "2026-01-01",
            "--to",
            "2026-01-31",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "--json",
            "statements",
            "supersede",
            "stm-000001",
            "--reason",
            "late docket",
            "--force",
            "--preview",
        )
        == 0
    )
    preview = json.loads(capsys.readouterr().out)["preview"]
    assert preview["closing_value_cents"] == 3000
    assert preview["id"] is None
    assert run(ready, "--json", "statements", "show", "stm-000001") == 0
    assert json.loads(capsys.readouterr().out)["statement"]["status"] == "issued"
