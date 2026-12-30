"""Exact money arithmetic.

Money is integer cents everywhere: in the schema, in the domain layer and in
reports. Text is parsed once, at the edge, through :class:`~decimal.Decimal` so
that ``19.99`` becomes ``1999`` and ``19.995`` is refused rather than rounded.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation

from tarekeep.errors import InputError

AMOUNT_PATTERN = re.compile(r"^-?(?:0|[1-9][0-9]*)(?:\.[0-9]{1,2})?$")
MAX_ABS_CENTS = 100_000_000_000


def parse_cents(text: str, *, field: str = "amount", allow_negative: bool = False) -> int:
    """Parse a decimal money string into integer cents.

    Refuses fractions of a cent, exponents, separators and stray characters
    instead of guessing what the caller meant.
    """
    candidate = text.strip()
    if not AMOUNT_PATTERN.match(candidate):
        raise InputError(
            f"{field} must be a plain decimal amount with at most two decimals",
            code="input.invalid_amount",
            field=field,
            value=text,
        )
    try:
        amount = Decimal(candidate)
    except InvalidOperation as exc:  # pragma: no cover - the pattern already gates this
        raise InputError(
            f"{field} is not a decimal amount",
            code="input.invalid_amount",
            field=field,
            value=text,
        ) from exc
    if amount < 0 and not allow_negative:
        raise InputError(
            f"{field} must not be negative",
            code="input.invalid_amount",
            field=field,
            value=text,
        )
    cents = amount * 100
    if cents != cents.to_integral_value():
        raise InputError(
            f"{field} has a fraction of a cent",
            code="input.invalid_amount",
            field=field,
            value=text,
        )
    result = int(cents)
    if abs(result) > MAX_ABS_CENTS:
        raise InputError(
            f"{field} is beyond the supported range",
            code="input.invalid_amount",
            field=field,
            value=text,
        )
    return result


def require_amount_range(cents: int, *, field: str = "amount") -> int:
    """Refuse an amount that is negative or beyond the supported range."""
    if cents < 0:
        raise InputError(
            f"{field} must not be negative",
            code="input.invalid_amount",
            field=field,
            value=cents,
        )
    if cents > MAX_ABS_CENTS:
        raise InputError(
            f"{field} is beyond the supported range",
            code="input.invalid_amount",
            field=field,
            value=cents,
        )
    return cents


def format_cents(cents: int) -> str:
    """Render integer cents as a fixed two-decimal string with a sign."""
    sign = "-" if cents < 0 else ""
    whole, part = divmod(abs(cents), 100)
    return f"{sign}{whole}.{part:02d}"


def split_cents(total: int, weights: Sequence[int]) -> list[int]:
    """Allocate ``total`` cents across ``weights`` with no lost or invented cent.

    Uses the largest-remainder method: each share gets its floor, then the
    leftover cents go one each to the shares with the largest fractional
    remainder, ties broken by position so the result is deterministic.
    """
    if not weights:
        raise InputError("split needs at least one weight", code="input.invalid_split")
    if any(weight < 0 for weight in weights):
        raise InputError("split weights must not be negative", code="input.invalid_split")
    weight_total = sum(weights)
    if weight_total == 0:
        raise InputError("split weights must not all be zero", code="input.invalid_split")
    shares = [total * weight // weight_total for weight in weights]
    remainders = sorted(
        range(len(weights)),
        key=lambda index: (-(total * weights[index] % weight_total), index),
    )
    leftover = total - sum(shares)
    for index in remainders[:leftover]:
        shares[index] += 1
    return shares
