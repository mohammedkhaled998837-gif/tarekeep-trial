"""The numbers that should be in the pool and are not.

A delivery arrives numbered 1001 to 1050 and forty-seven go on the books: three crates were
left on the lorry, or one number was mistyped. Nothing in the pool says which. This walks a
range of numbers and reports the ones nobody has, so the gap is found while the driver is
still in the yard.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from tarekeep.errors import InputError

MAX_RANGE = 2000


@dataclass(frozen=True)
class SerialGaps:
    """The numbers in a range the pool does not hold."""

    prefix: str
    first: str
    last: str
    expected: int
    present: tuple[str, ...]
    missing: tuple[str, ...]

    def payload(self) -> dict[str, object]:
        """The reading as the JSON surface shows it."""
        return {
            "prefix": self.prefix,
            "first": self.first,
            "last": self.last,
            "expected": self.expected,
            "present": len(self.present),
            "missing": list(self.missing),
            "missing_count": len(self.missing),
        }


def serial_gaps(
    connection: sqlite3.Connection,
    *,
    prefix: str,
    start: int,
    end: int,
    width: int | None = None,
) -> SerialGaps:
    """Which numbers between two stamps the pool has, and which it does not.

    A serial that was retired still counts as present: the container existed and the record
    says what became of it. Only a number nobody ever registered is a gap.
    """
    if start < 0 or end < 0:
        raise InputError("the range cannot start below zero", code="input.start_negative")
    if end < start:
        raise InputError("the range ends before it starts", code="input.range_backwards")
    if end - start + 1 > MAX_RANGE:
        raise InputError(
            f"a range covers at most {MAX_RANGE} numbers",
            code="container.range_too_wide",
            expected=end - start + 1,
        )
    digits = len(str(start)) if width is None else width
    wanted = [f"{prefix}{str(number).zfill(digits)}" for number in range(start, end + 1)]
    held = {
        str(row[0])
        for row in connection.execute(
            """
            SELECT serial FROM containers
            WHERE serial >= ? AND serial <= ? AND serial LIKE ?
            """,
            (wanted[0], wanted[-1], f"{prefix}%"),
        ).fetchall()
    }
    present = tuple(serial for serial in wanted if serial in held)
    missing = tuple(serial for serial in wanted if serial not in held)
    return SerialGaps(
        prefix=prefix,
        first=wanted[0],
        last=wanted[-1],
        expected=len(wanted),
        present=present,
        missing=missing,
    )
