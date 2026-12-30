"""Money parsing, formatting and allocation."""

from __future__ import annotations

import pytest

from tarekeep.errors import InputError
from tarekeep.money import format_cents, parse_cents, split_cents


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("0", 0),
        ("0.00", 0),
        ("19.99", 1999),
        ("19.9", 1990),
        ("7", 700),
        (" 12.34 ", 1234),
        ("1250000.05", 125_000_005),
    ],
)
def test_parse_cents_accepts_plain_decimals(text: str, expected: int) -> None:
    assert parse_cents(text) == expected


@pytest.mark.parametrize(
    "text",
    ["", "  ", "1.234", "1e3", "1,000.00", "12.", ".5", "abc", "+5.00", "0x10", "٣٤"],
)
def test_parse_cents_refuses_anything_else(text: str) -> None:
    with pytest.raises(InputError) as caught:
        parse_cents(text)
    assert caught.value.code == "input.invalid_amount"
    assert caught.value.details["value"] == text


def test_parse_cents_refuses_a_fraction_of_a_cent() -> None:
    with pytest.raises(InputError) as caught:
        parse_cents("0.005")
    assert caught.value.code == "input.invalid_amount"


def test_parse_cents_refuses_negative_unless_asked() -> None:
    with pytest.raises(InputError) as caught:
        parse_cents("-1.00")
    assert caught.value.code == "input.invalid_amount"
    assert parse_cents("-1.00", allow_negative=True) == -100


def test_parse_cents_refuses_amounts_beyond_the_range() -> None:
    with pytest.raises(InputError) as caught:
        parse_cents("99999999999.00")
    assert caught.value.code == "input.invalid_amount"


@pytest.mark.parametrize(
    ("cents", "expected"),
    [
        (0, "0.00"),
        (5, "0.05"),
        (50, "0.50"),
        (1999, "19.99"),
        (-1999, "-19.99"),
        (123456789, "1234567.89"),
    ],
)
def test_format_cents(cents: int, expected: str) -> None:
    assert format_cents(cents) == expected


def test_parse_and_format_round_trip() -> None:
    for cents in (0, 1, 99, 100, 101, 999_999, -42):
        assert parse_cents(format_cents(cents), allow_negative=True) == cents


def test_split_cents_keeps_every_cent() -> None:
    shares = split_cents(1000, [1, 1, 1])
    assert shares == [334, 333, 333]
    assert sum(shares) == 1000


def test_split_cents_follows_weights() -> None:
    assert split_cents(1000, [3, 1]) == [750, 250]


def test_split_cents_breaks_ties_by_position() -> None:
    assert split_cents(10, [1, 1, 1]) == [4, 3, 3]


def test_split_cents_handles_a_zero_weight() -> None:
    assert split_cents(500, [0, 5]) == [0, 500]


def test_split_cents_refuses_empty_weights() -> None:
    with pytest.raises(InputError) as caught:
        split_cents(100, [])
    assert caught.value.code == "input.invalid_split"


def test_split_cents_refuses_negative_weights() -> None:
    with pytest.raises(InputError) as caught:
        split_cents(100, [5, -1])
    assert caught.value.code == "input.invalid_split"


def test_split_cents_refuses_all_zero_weights() -> None:
    with pytest.raises(InputError) as caught:
        split_cents(100, [0, 0])
    assert caught.value.code == "input.invalid_split"
