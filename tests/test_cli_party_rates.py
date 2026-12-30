"""Agreed deposits through the real entry point."""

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
def depot(tmp_path: Path) -> Path:
    """One crate type at 5.00, one customer, stock on site."""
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
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-20")
        == 0
    )
    return db


def test_an_agreed_rate_reads_back(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "parties", "rate", "ACME", "CRATE", "--deposit", "6.50", "--from", "2026-12-01")
        == 0
    )
    output = capsys.readouterr().out
    assert "ACME  CRATE  6.50  from 2026-12-01" in output


def test_the_issue_charges_the_agreed_price(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "parties", "rate", "ACME", "CRATE", "--deposit", "6.50", "--from", "2026-12-01")
        == 0
    )
    capsys.readouterr()
    assert (
        entrypoint(
            [
                "--db",
                str(depot),
                "--at",
                AT,
                "--actor",
                SIGNER,
                "--json",
                "movements",
                "issue",
                "--type",
                "CRATE",
                "--party",
                "ACME",
                "--quantity",
                "10",
                "--on",
                "2026-12-27",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert entrypoint(["--db", str(depot), "--at", AT, "--json", "reports", "exposure"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["total_value_cents"] == 6500


def test_the_agreements_list_by_party(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "parties",
            "rate",
            "ACME",
            "CRATE",
            "--deposit",
            "6.50",
            "--from",
            "2026-12-01",
            "--note",
            "volume deal",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "parties", "rates", "ACME") == 0
    output = capsys.readouterr().out
    assert "6.50" in output
    assert "volume deal" in output


def test_a_backdated_agreement_is_a_rule_refusal(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "parties", "rate", "ACME", "CRATE", "--deposit", "6.50", "--from", "2026-12-20")
        == 0
    )
    capsys.readouterr()
    assert (
        run(depot, "parties", "rate", "ACME", "CRATE", "--deposit", "7.00", "--from", "2026-12-10")
        == 1
    )
    assert "rate.not_append_only" in capsys.readouterr().err


def test_the_party_page_names_the_price_it_pays(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "parties", "rate", "ACME", "CRATE", "--deposit", "6.50", "--from", "2026-12-01")
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            depot,
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "ACME",
            "--quantity",
            "10",
            "--on",
            "2026-12-27",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "parties", "show", "ACME") == 0
    output = capsys.readouterr().out
    assert "price      CRATE    6.50     (agreed)" in output


def test_the_party_page_says_list_price_without_an_agreement(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "ACME",
            "--quantity",
            "5",
            "--on",
            "2026-12-27",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "parties", "show", "ACME") == 0
    assert "(list price)" in capsys.readouterr().out


def test_the_rate_list_can_show_only_the_price_in_force_today(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A price list is read as it stands, not as its whole history."""
    for deposit, start in (("6.50", "2026-12-01"), ("7.25", "2026-12-10")):
        assert (
            run(
                depot,
                "parties",
                "rate",
                "ACME",
                "CRATE",
                "--deposit",
                deposit,
                "--from",
                start,
            )
            == 0
        )
        capsys.readouterr()
    assert run(depot, "--json", "parties", "rates", "ACME", "--current") == 0
    current = json.loads(capsys.readouterr().out)
    assert current["current_only"] is True
    assert [row["deposit_cents"] for row in current["party_rates"]] == [725]
    assert run(depot, "--json", "parties", "rates", "ACME") == 0
    assert json.loads(capsys.readouterr().out)["count"] == 2


def test_the_contact_details_are_recorded_and_shown(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "contact", "ACME", "--phone", "+20 100 000 0000") == 0
    capsys.readouterr()
    assert run(depot, "parties", "show", "ACME") == 0
    shown = capsys.readouterr().out
    assert "phone      +20 100 000 0000" in shown
    assert "email      -" in shown
    assert run(depot, "--json", "parties", "contact", "ACME", "--email", "a@b.example") == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["party"]["email"] == "a@b.example"
    assert payload["party"]["phone"] == "+20 100 000 0000"
    assert run(depot, "parties", "contact", "ACME") == 2


def test_the_party_list_can_show_who_has_no_contact_detail(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The list of names nobody can ring is the one to fix first."""
    assert run(depot, "parties", "contact", "ACME", "--phone", "+20 100 000 0000") == 0
    capsys.readouterr()
    assert run(depot, "--json", "parties", "list", "--without-contact") == 0
    missing = json.loads(capsys.readouterr().out)
    assert missing["parties"] == []
    assert run(depot, "--json", "parties", "list") == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed["count"] == 1
    assert listed["parties"][0]["phone"] == "+20 100 000 0000"


def test_the_party_list_answers_to_a_name_fragment(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An operator knows the shop as "Acme", not as the code on the docket."""
    assert run(depot, "--json", "parties", "list", "--search", "baker") == 0
    found = json.loads(capsys.readouterr().out)
    assert [party["code"] for party in found["parties"]] == ["ACME"]
    assert run(depot, "--json", "parties", "list", "--search", "nothing-like-this") == 0
    assert json.loads(capsys.readouterr().out)["parties"] == []


def test_the_delivery_address_is_recorded_and_shown(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "contact", "ACME", "--address", "12 Nile Street, Giza") == 0
    capsys.readouterr()
    assert run(depot, "parties", "show", "ACME") == 0
    assert "address    12 Nile Street, Giza" in capsys.readouterr().out


def test_the_party_list_can_be_written_for_the_driver(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "parties.csv"
    assert run(depot, "parties", "list", "--out", str(target)) == 0
    capsys.readouterr()
    written = target.read_text().splitlines()
    assert written[0] == "code,name,role,active,phone,email,address"
