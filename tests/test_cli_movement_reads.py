"""The journal through the command line: the lists, one entry, and the reversal."""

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
    assert run(ledger, "--actor", SIGNER, "parties", "add", "beta", "Beta Foods") == 0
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
    assert (
        run(
            ledger,
            "--actor",
            SIGNER,
            "movements",
            "intake",
            "--type",
            "CRATE",
            "--quantity",
            "100",
            "--on",
            "2026-01-01",
        )
        == 0
    )
    for serial in ("K-1", "K-2"):
        assert (
            run(
                ledger,
                "--actor",
                SIGNER,
                "containers",
                "register",
                serial,
                "--type",
                "KEG50",
                "--acquired",
                "2026-01-01",
            )
            == 0
        )
    return ledger


def test_movement_list_json(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(
        ready,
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
    )
    capsys.readouterr()
    assert run(ready, "--json", "movements", "list") == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["count"] == 2
    issued = [item for item in payload["movements"] if item["kind"] == "issue"]
    assert len(issued) == 1
    assert issued[0]["to_party_id"] == "pty-000001"


def test_movement_list_for_one_party(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(
        ready,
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
    )
    capsys.readouterr()
    assert run(ready, "movements", "list", "--party", "BETA") == 0
    assert capsys.readouterr().out.strip() == "(nothing to show)"
    assert run(ready, "movements", "list", "--party", "ACME") == 0
    assert "issue" in capsys.readouterr().out


def test_movement_list_filters_by_type_and_period(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(
        ready,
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
    capsys.readouterr()
    assert run(ready, "movements", "list", "--type", "KEG50", "--since", "2026-01-01") == 0
    assert "issue" in capsys.readouterr().out
    assert run(ready, "movements", "list", "--type", "CRATE", "--since", "2026-01-01") == 0
    listed = capsys.readouterr().out
    assert "issue  " not in listed
    assert run(ready, "movements", "list", "--until", "2025-12-31") == 0
    assert capsys.readouterr().out.strip() == "(nothing to show)"


def test_movement_show_carries_its_trace(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(
        ready,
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
        "--reference",
        "docket 4411",
    )
    capsys.readouterr()
    assert run(ready, "--json", "movements", "show", "mov-000002") == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["movement"]["reference"] == "docket 4411"
    assert payload["container_ids"] == ["ctr-000001"]
    assert payload["holdings_opened"][0]["rate_cents"] == 3000
    assert payload["audit"][0]["action"] == "movement.issue"
    assert run(ready, "movements", "show", "mov-000002") == 0
    shown = capsys.readouterr().out
    assert "containers ctr-000001" in shown
    assert "signed" in shown


def test_movement_show_refuses_an_unknown_id(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(ready, "movements", "show", "mov-000404") == 2
    assert "movement.unknown" in capsys.readouterr().err


def test_reverse_command_undoes_a_wrong_entry(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(
        ready,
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
    )
    capsys.readouterr()
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "movements",
            "reverse",
            "mov-000002",
            "--reason",
            "wrong party on the docket",
        )
        == 0
    )
    assert "return  1 x KEG50" in capsys.readouterr().out
    assert run(ready, "containers", "show", "K-1") == 0
    assert "state      available" in capsys.readouterr().out


def test_reverse_refuses_an_unknown_movement(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(ready, "--actor", SIGNER, "movements", "reverse", "mov-000404", "--reason", "typo") == 2
    )
    assert "movement.unknown" in capsys.readouterr().err


def test_the_list_can_be_narrowed_to_one_actor_and_kind(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A supervisor reviewing one person's entries asks for exactly that."""
    capsys.readouterr()
    assert (
        run(
            ready,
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
    capsys.readouterr()
    assert run(ready, "movements", "list", "--actor", SIGNER, "--kind", "issue") == 0
    output = capsys.readouterr().out
    assert "issue" in output
    assert "intake" not in output
    assert "K-1" not in output, "the list shows the movement, not the serial"
    assert run(ready, "movements", "list", "--kind", "loss") == 0
    assert "(nothing to show)" in capsys.readouterr().out
    assert run(ready, "movements", "list", "--kind", "nonsense") == 2
    assert "input" in capsys.readouterr().err


def test_a_container_note_can_be_changed_and_cleared(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The lid was fixed: the note that said otherwise has to be able to change."""
    assert (
        run(ready, "--actor", SIGNER, "containers", "note", "K-1", "--text", "dent on the lid") == 0
    )
    capsys.readouterr()
    assert run(ready, "--json", "containers", "show", "K-1") == 0
    assert json.loads(capsys.readouterr().out)["container"]["note"] == "dent on the lid"
    assert run(ready, "--actor", SIGNER, "containers", "note", "K-1", "--text", "") == 0
    capsys.readouterr()
    assert run(ready, "--json", "containers", "show", "K-1") == 0
    assert json.loads(capsys.readouterr().out)["container"]["note"] is None


def test_the_journal_can_be_searched_by_what_was_written_on_it(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An operator remembers the docket by what it said, not by its identifier."""
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "movements",
            "issue",
            "--type",
            "KEG50",
            "--party",
            "acme",
            "--serial",
            "K-1",
            "--on",
            "2026-12-02",
            "--note",
            "the pallet for the corner shop",
        )
        == 0
    )
    capsys.readouterr()
    assert run(ready, "--json", "movements", "list", "--search", "corner shop") == 0
    found = json.loads(capsys.readouterr().out)
    assert found["count"] == 1
    assert run(ready, "--json", "movements", "list", "--search", "nothing like this") == 0
    assert json.loads(capsys.readouterr().out)["count"] == 0
