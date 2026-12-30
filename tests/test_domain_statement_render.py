"""Rendering a statement as a document a customer can be sent."""

from __future__ import annotations

from datetime import date
from html.parser import HTMLParser
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint
from tarekeep.clock import FixedClock
from tarekeep.domain import movements
from tarekeep.domain.container_types import create_type
from tarekeep.domain.containers import register
from tarekeep.domain.parties import create_party
from tarekeep.domain.statement_render import render_statement
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor, Party
from tarekeep.spec.statement_models import Statement
from tarekeep.store import Database

JANUARY = date(2026, 1, 1)
AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


class Tags(HTMLParser):
    """Collect the tags and text a rendered page contains."""

    def __init__(self) -> None:
        super().__init__()
        self.tags: list[str] = []
        self.text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag)

    def handle_data(self, data: str) -> None:
        self.text.append(data)


@pytest.fixture
def issued(database: Database, clock: FixedClock, supervisor: Actor) -> Party:
    """One customer holding one keg issued on 5 January."""
    with database.transaction() as connection:
        create_type(
            connection,
            clock,
            actor=supervisor,
            code="KEG50",
            name="Fifty litre keg",
            tracking=Tracking.SERIAL,
            deposit_cents=3000,
            effective_from=JANUARY,
        )
        customer = create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        register(
            connection,
            clock,
            actor=supervisor,
            serial="K-1",
            type_reference="KEG50",
            acquired_on=JANUARY,
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 5),
            serials=("K-1",),
        )
    return customer


def _generate(database: Database, capsys: pytest.CaptureFixture[str]) -> str:
    assert (
        entrypoint(
            [
                "--db",
                str(database.path),
                "--at",
                AT,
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
            ]
        )
        == 0
    )
    return capsys.readouterr().out.split()[1]


def test_the_page_carries_the_figures(
    issued: Party, database: Database, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    statement_id = _generate(database, capsys)
    target = tmp_path / "statement.html"
    assert (
        entrypoint(
            ["--db", str(database.path), "statements", "render", statement_id, "--out", str(target)]
        )
        == 0
    )
    body = target.read_text()
    assert "<!doctype html>" in body
    assert "Acme (ACME)" in body
    assert "2026-01-01 to 2026-01-31" in body
    assert "30.00" in body
    assert "KEG50" in body
    assert "issue" in body


def test_the_page_is_self_contained(
    issued: Party, database: Database, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """No stylesheet, script or image to fetch: the file opens anywhere."""
    statement_id = _generate(database, capsys)
    target = tmp_path / "statement.html"
    entrypoint(
        ["--db", str(database.path), "statements", "render", statement_id, "--out", str(target)]
    )
    body = target.read_text()
    assert "<script" not in body
    assert "<link" not in body
    assert "<img" not in body
    parser = Tags()
    parser.feed(body)
    assert "table" in parser.tags
    assert "td" in parser.tags
    assert "html" in parser.tags


def test_the_page_escapes_what_the_ledger_holds(
    issued: Party, database: Database, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A party name is data, not markup."""
    with database.transaction() as connection:
        connection.execute("UPDATE parties SET name = ? WHERE code = 'ACME'", ("Acme & <Sons>",))
    statement_id = _generate(database, capsys)
    target = tmp_path / "statement.html"
    entrypoint(
        ["--db", str(database.path), "statements", "render", statement_id, "--out", str(target)]
    )
    body = target.read_text()
    assert "Acme &amp; &lt;Sons&gt;" in body
    assert "<Sons>" not in body


def test_the_batch_puts_one_statement_on_each_page(
    issued: Party,
    database: Database,
    clock: FixedClock,
    supervisor: Actor,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A run of statements is one file: an index, then a page each."""
    with database.transaction() as connection:
        create_party(
            connection,
            clock,
            actor=supervisor,
            code="BOLT",
            name="Bolt Bakery",
            role=PartyRole.CUSTOMER,
        )
    _generate(database, capsys)
    assert (
        entrypoint(
            [
                "--db",
                str(database.path),
                "--at",
                AT,
                "--actor",
                SIGNER,
                "statements",
                "generate",
                "--party",
                "BOLT",
                "--from",
                "2026-01-01",
                "--to",
                "2026-01-31",
            ]
        )
        == 0
    )
    capsys.readouterr()
    target = tmp_path / "batch.html"
    assert (
        entrypoint(
            [
                "--db",
                str(database.path),
                "statements",
                "render-all",
                "--from",
                "2026-01-01",
                "--to",
                "2026-01-31",
                "--out",
                str(target),
            ]
        )
        == 0
    )
    assert "wrote 2 statement(s)" in capsys.readouterr().out
    body = target.read_text()
    assert body.count('<div class="page">') == 3
    assert "BOLT Bolt Bakery" in body
    assert "Closing in total" in body
    assert "Acme (ACME)" in body


def test_a_statement_says_how_to_ask_about_it() -> None:
    """The customer reading the page needs a number to ring, when the depot knows one."""
    statement = Statement(
        id="stm-000001",
        party_id="pty-000001",
        period_start=date(2026, 1, 1),
        period_end=date(2026, 1, 31),
        status="issued",
        opening_value_cents=0,
        issued_value_cents=3000,
        refunded_value_cents=0,
        forfeited_value_cents=0,
        closing_value_cents=3000,
    )
    reachable = Party(
        id="pty-000001",
        code="ACME",
        name="Acme",
        role=PartyRole.CUSTOMER,
        active=True,
        phone="+20 100 000 0000",
        email="accounts@acme.example",
    )
    page = render_statement(statement=statement, party=reachable, type_codes={})
    assert "Questions about this statement: +20 100 000 0000 or accounts@acme.example" in page
    silent = Party(id="pty-000002", code="BORE", name="Bore", role=PartyRole.CUSTOMER, active=True)
    assert "Questions about this statement" not in render_statement(
        statement=statement, party=silent, type_codes={}
    )
