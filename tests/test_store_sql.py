"""Query helpers and sequence numbering."""

from __future__ import annotations

import pytest

from tarekeep.errors import StoreError
from tarekeep.store import Database
from tarekeep.store.sequences import next_identifier
from tarekeep.store.sql import (
    bind_list,
    fetch_all,
    fetch_one,
    fetch_value,
    require_direction,
    require_identifier,
)


def test_bind_list_encodes_json() -> None:
    assert bind_list(["a", "b"]) == '["a","b"]'
    assert bind_list([]) == "[]"


def test_in_list_reads_a_json_parameter(database: Database) -> None:
    with database.transaction() as connection:
        for prefix in ("act", "pty", "cty"):
            connection.execute(
                "INSERT INTO sequences (prefix, next_value) VALUES (?, 1)", (prefix,)
            )
        rows = fetch_all(
            connection,
            "SELECT prefix FROM sequences WHERE prefix IN (SELECT value FROM json_each(:wanted)) "
            "ORDER BY prefix",
            {"wanted": bind_list(["act", "cty"])},
        )
    assert [row["prefix"] for row in rows] == ["act", "cty"]


def test_fetch_helpers_return_none_when_nothing_matches(database: Database) -> None:
    assert fetch_one(database.connection, "SELECT * FROM sequences WHERE prefix = 'act'") is None
    assert fetch_value(database.connection, "SELECT count(*) FROM sequences") == 0


def test_identifier_allowlist_refuses_unknown_names() -> None:
    allowed = frozenset({"name", "code"})
    assert require_identifier("name", allowed) == "name"
    with pytest.raises(StoreError) as caught:
        require_identifier("name; DROP TABLE parties", allowed)
    assert caught.value.code == "store.identifier_refused"


@pytest.mark.parametrize(("value", "expected"), [("asc", "ASC"), (" DESC ", "DESC")])
def test_direction_accepts_the_two_sorts(value: str, expected: str) -> None:
    assert require_direction(value) == expected


def test_direction_refuses_anything_else() -> None:
    with pytest.raises(StoreError) as caught:
        require_direction("sideways")
    assert caught.value.code == "store.direction_refused"


def test_sequences_are_per_prefix_and_monotonic(database: Database) -> None:
    with database.transaction() as connection:
        assert next_identifier(connection, "act") == "act-000001"
        assert next_identifier(connection, "act") == "act-000002"
        assert next_identifier(connection, "pty") == "pty-000001"


def test_sequence_is_not_consumed_by_a_rolled_back_transaction(database: Database) -> None:
    with database.transaction() as connection:
        assert next_identifier(connection, "mov") == "mov-000001"
    with pytest.raises(RuntimeError), database.transaction() as connection:
        next_identifier(connection, "mov")
        raise RuntimeError("write refused")
    with database.transaction() as connection:
        assert next_identifier(connection, "mov") == "mov-000002"


def test_sequence_refuses_an_unknown_prefix(database: Database) -> None:
    with database.transaction() as connection, pytest.raises(StoreError) as caught:
        next_identifier(connection, "zzz")
    assert caught.value.code == "store.unknown_prefix"
