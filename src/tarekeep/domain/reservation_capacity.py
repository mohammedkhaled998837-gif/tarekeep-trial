"""What a promise costs the pool: how much of a type is still free.

A pooled type is counted, not serialised, so the pool's own balance is the only
truth about what is on site. A promise is weighed against that balance less the
promises still standing: the answer decides whether the next order can be taken,
and it is asked by both the reservation commands and the capacity page.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from tarekeep.clock import to_iso_date
from tarekeep.domain.permissions import require_capability
from tarekeep.domain.pool_balances import total_on_site
from tarekeep.errors import RuleViolation
from tarekeep.spec.enums import Capability, ReservationStatus
from tarekeep.spec.models import Actor


def reserved_quantity(
    connection: sqlite3.Connection,
    *,
    type_id: str,
    as_of: date,
    excluding: str | None = None,
) -> int:
    """How many of a type are already promised and still standing on ``as_of``.

    A promise stops standing when it is closed, or when its expiry day has gone
    by without anyone writing the lapse down. Both are counted here, so the
    answer does not depend on whether the sweep has run.
    """
    row = connection.execute(
        """
        SELECT COALESCE(SUM(quantity), 0) AS promised
        FROM reservations
        WHERE type_id = :type_id
          AND status = :open
          AND expires_on >= :as_of
          AND id IS NOT :excluding
        """,
        {
            "type_id": type_id,
            "open": ReservationStatus.OPEN.value,
            "as_of": to_iso_date(as_of),
            "excluding": excluding,
        },
    ).fetchone()
    return int(row["promised"])


def free_quantity(connection: sqlite3.Connection, *, type_id: str, as_of: date) -> int:
    """What is on site and not already promised to somebody."""
    on_site = total_on_site(connection, type_id=type_id)
    return on_site - reserved_quantity(connection, type_id=type_id, as_of=as_of)


def capacity(
    connection: sqlite3.Connection,
    *,
    as_of: date,
    type_id: str | None = None,
) -> list[dict[str, Any]]:
    """On-site, promised and free for each pooled type, with what it is worth.

    The rows are keyed by type so a depot can see at a glance which crate is
    fully spoken for before it takes another order.
    """
    conditions = "" if type_id is None else "WHERE t.id = :type_id"
    parameters: dict[str, Any] = {} if type_id is None else {"type_id": type_id}
    rows = connection.execute(
        f"""
        SELECT t.id AS type_id, t.code, t.name, t.tracking,
               COALESCE((SELECT SUM(quantity) FROM pool_balances AS b
                         WHERE b.type_id = t.id AND b.party_id IS NULL), 0) AS on_site
        FROM container_types AS t
        {conditions}
        ORDER BY t.code
        """,
        parameters,
    ).fetchall()
    result: list[dict[str, Any]] = []
    for row in rows:
        on_site = int(row["on_site"])
        promised = reserved_quantity(connection, type_id=str(row["type_id"]), as_of=as_of)
        result.append(
            {
                "type_id": str(row["type_id"]),
                "type_code": str(row["code"]),
                "type_name": str(row["name"]),
                "tracking": str(row["tracking"]),
                "on_site": on_site,
                "reserved": promised,
                "free": on_site - promised,
            }
        )
    return result


def protect_promises(
    connection: sqlite3.Connection,
    *,
    actor: Actor,
    party_id: str,
    type_id: str,
    quantity: int,
    today: date,
    reason: str | None,
) -> None:
    """Protect other customers' outstanding orders against any new issue from the yard."""
    rows = connection.execute(
        """SELECT r.id,p.code,r.quantity FROM reservations r JOIN parties p ON p.id=r.party_id
           WHERE r.type_id=? AND r.party_id<>? AND r.status='open' AND r.expires_on>=?
           ORDER BY r.pickup_on,r.id""",
        (type_id, party_id, today.isoformat()),
    ).fetchall()
    if not rows:
        return
    left = total_on_site(connection, type_id=type_id) - quantity
    promised = sum(row[2] for row in rows)
    if 0 <= left < promised:
        if not reason:
            orders = ", ".join(f"{rid} {code} ({qty})" for rid, code, qty in rows)
            raise RuleViolation(
                f"only {left} would remain, {promised} promised to {orders}. "
                'Use --over-promise "reason" to proceed.',
                code="reservation.stock_promised",
                remaining=left,
                promised=promised,
                reservations=[r[0] for r in rows],
            )
        require_capability(actor, Capability.MANAGE_MASTER_DATA)
