"""What happened to the promises made for a period: kept, dropped or broken.

A reservation is a promise about a day, so the honest question about a month is
not how many promises were made but how many were kept. A promise is kept when the
issue that collected it closed it, dropped when the operator cancelled it, and
broken when its day went by with nobody collecting and the row lapsed.

The count is by pickup day, not by when the row was written: a promise made in
November for a December pickup belongs to December.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.spec.enums import ReservationStatus

OPEN = ReservationStatus.OPEN.value
FULFILLED = ReservationStatus.FULFILLED.value
CANCELLED = ReservationStatus.CANCELLED.value
EXPIRED = ReservationStatus.EXPIRED.value


@dataclass(frozen=True)
class PromiseOutcome:
    """One party's promises for a period, by how they ended."""

    party_id: str
    party_code: str
    promised: int
    kept: int
    by_hand: int
    broken: int
    dropped: int
    still_open: int

    @property
    def kept_share(self) -> float:
        """The share of settled promises that were kept, as a percentage.

        Open promises are left out: a promise whose day has not come is neither
        kept nor broken, and counting it as broken would make every fresh month
        look bad.
        """
        settled = self.kept + self.broken + self.dropped
        return 0.0 if settled == 0 else round(100 * self.kept / settled, 1)

    def payload(self) -> dict[str, object]:
        return {
            "party_id": self.party_id,
            "party_code": self.party_code,
            "promised": self.promised,
            "kept": self.kept,
            "by_hand": self.by_hand,
            "broken": self.broken,
            "dropped": self.dropped,
            "still_open": self.still_open,
            "kept_share": self.kept_share,
        }


def outcomes(
    connection: sqlite3.Connection, *, period_start: date, period_end: date
) -> list[PromiseOutcome]:
    """Promises with a pickup day in the period, per party, worst record first."""
    rows = connection.execute(
        """
        SELECT p.id AS party_id, p.code AS party_code,
               COALESCE(SUM(r.quantity), 0) AS promised,
               SUM(CASE WHEN r.status=:kept AND r.by_hand=0 THEN r.quantity ELSE 0 END) AS kept,
               SUM(r.by_hand*r.quantity) AS by_hand,
               COALESCE(SUM(CASE WHEN r.status = :broken THEN r.quantity ELSE 0 END), 0) AS broken,
               COALESCE(SUM(CASE WHEN r.status = :dropped THEN r.quantity ELSE 0 END), 0)
                   AS dropped,
               COALESCE(SUM(CASE WHEN r.status = :open THEN r.quantity ELSE 0 END), 0)
                   AS still_open
        FROM reservations AS r
        JOIN parties AS p ON p.id = r.party_id
        WHERE r.pickup_on >= :period_start AND r.pickup_on <= :period_end
        GROUP BY p.id, p.code
        ORDER BY broken DESC, dropped DESC, p.code
        """,
        {
            "kept": FULFILLED,
            "broken": EXPIRED,
            "dropped": CANCELLED,
            "open": OPEN,
            "period_start": to_iso_date(period_start),
            "period_end": to_iso_date(period_end),
        },
    ).fetchall()
    return [
        PromiseOutcome(
            party_id=str(row["party_id"]),
            party_code=str(row["party_code"]),
            promised=int(row["promised"]),
            kept=int(row["kept"]),
            by_hand=int(row["by_hand"]),
            broken=int(row["broken"]),
            dropped=int(row["dropped"]),
            still_open=int(row["still_open"]),
        )
        for row in rows
    ]


@dataclass(frozen=True)
class PromiseDay:
    """One pickup day's promises, by how they ended."""

    day: date
    promised: int
    kept: int
    by_hand: int
    broken: int
    dropped: int
    still_open: int

    @property
    def kept_share(self) -> float:
        """The share of that day's settled promises that were kept, as a percentage."""
        settled = self.kept + self.broken + self.dropped
        return 0.0 if settled == 0 else round(100 * self.kept / settled, 1)

    def payload(self) -> dict[str, object]:
        return {
            "day": self.day.isoformat(),
            "promised": self.promised,
            "kept": self.kept,
            "by_hand": self.by_hand,
            "broken": self.broken,
            "dropped": self.dropped,
            "still_open": self.still_open,
            "kept_share": self.kept_share,
        }


def by_day(
    connection: sqlite3.Connection, *, period_start: date, period_end: date
) -> list[PromiseDay]:
    """The same promises read by pickup day: the days that were promised hardest.

    A month that looks healthy overall can hide one Friday where nobody came, and
    that is the day an operator staffs for.
    """
    rows = connection.execute(
        """
        SELECT r.pickup_on AS day,
               COALESCE(SUM(r.quantity), 0) AS promised,
               SUM(CASE WHEN r.status=:kept AND r.by_hand=0 THEN r.quantity ELSE 0 END) AS kept,
               SUM(r.by_hand*r.quantity) AS by_hand,
               COALESCE(SUM(CASE WHEN r.status = :broken THEN r.quantity ELSE 0 END), 0) AS broken,
               COALESCE(SUM(CASE WHEN r.status = :dropped THEN r.quantity ELSE 0 END), 0)
                   AS dropped,
               COALESCE(SUM(CASE WHEN r.status = :open THEN r.quantity ELSE 0 END), 0)
                   AS still_open
        FROM reservations AS r
        WHERE r.pickup_on >= :period_start AND r.pickup_on <= :period_end
        GROUP BY r.pickup_on
        ORDER BY r.pickup_on
        """,
        {
            "kept": FULFILLED,
            "broken": EXPIRED,
            "dropped": CANCELLED,
            "open": OPEN,
            "period_start": to_iso_date(period_start),
            "period_end": to_iso_date(period_end),
        },
    ).fetchall()
    return [
        PromiseDay(
            day=date.fromisoformat(str(row["day"])),
            promised=int(row["promised"]),
            kept=int(row["kept"]),
            by_hand=int(row["by_hand"]),
            broken=int(row["broken"]),
            dropped=int(row["dropped"]),
            still_open=int(row["still_open"]),
        )
        for row in rows
    ]


def totals(rows: list[PromiseOutcome]) -> PromiseOutcome:
    """The whole period as one line, so a single number can be quoted."""
    promised = sum(row.promised for row in rows)
    kept = sum(row.kept for row in rows)
    broken = sum(row.broken for row in rows)
    dropped = sum(row.dropped for row in rows)
    still_open = sum(row.still_open for row in rows)
    return PromiseOutcome(
        party_id="",
        party_code="all",
        promised=promised,
        kept=kept,
        by_hand=sum(row.by_hand for row in rows),
        broken=broken,
        dropped=dropped,
        still_open=still_open,
    )
