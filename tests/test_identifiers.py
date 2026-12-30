"""Identifier formatting and parsing."""

from __future__ import annotations

import pytest

from tarekeep.errors import InputError
from tarekeep.identifiers import (
    CONTAINER,
    format_id,
    is_prefix,
    parse_id,
)


def test_format_id_pads_the_sequence() -> None:
    assert format_id(CONTAINER, 7) == "ctr-000007"
    assert format_id(CONTAINER, 1234567) == "ctr-1234567"


def test_parse_id_returns_prefix_and_sequence() -> None:
    assert parse_id("ctr-000007") == ("ctr", 7)


def test_parse_id_refuses_unknown_prefix() -> None:
    with pytest.raises(InputError) as caught:
        parse_id("zzz-000001")
    assert caught.value.code == "input.invalid_id"


def test_parse_id_refuses_malformed_text() -> None:
    with pytest.raises(InputError) as caught:
        parse_id("ctr7")
    assert caught.value.code == "input.invalid_id"


def test_format_id_refuses_unknown_prefix() -> None:
    with pytest.raises(InputError) as caught:
        format_id("zzz", 1)
    assert caught.value.code == "input.invalid_id"


def test_format_id_refuses_zero_sequence() -> None:
    with pytest.raises(InputError) as caught:
        format_id(CONTAINER, 0)
    assert caught.value.code == "input.invalid_id"


def test_is_prefix() -> None:
    assert is_prefix("ctr-000001", CONTAINER)
    assert not is_prefix("cty-000001", CONTAINER)
    assert not is_prefix("nonsense", CONTAINER)
