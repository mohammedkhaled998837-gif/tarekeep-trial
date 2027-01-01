"""The aged-loss run: writing off deposits that have been out too long.

An operator's terms say a deposit is forfeited after a set number of days. This
run finds those holdings, records one loss movement per party and type, and
consumes the lots oldest first. It is idempotent by construction: a lot that
has been consumed is no longer outstanding, so a second run on the same day
finds nothing left to charge.

A dry run writes the run record and nothing else, so an operator can see the
exposure before committing to it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from tarekeep.clock import Clock, to_iso_date, to_timestamp
from tarekeep.domain import periods, settings
from tarekeep.domain.container_types import require_type
from tarekeep.domain.holding_queries import outstanding_as_of
from tarekeep.domain.movement_writeoffs import write_off
from tarekeep.domain.permissions import require_capability
from tarekeep.errors import RuleViolation
from tarekeep.identifiers import AGED_RUN
from tarekeep.spec.enums import Capability, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store.sequences import next_identifier


@dataclass(frozen=True)
class AgedLot:
    """The aged quantity one party still holds of one type."""

    party_id: str
    type_id: str
    quantity: int
    value_cents: int


@dataclass(frozen=True)
class AgedLossOutcome:
    """What an aged-loss run found and, unless dry, charged."""

    run_id: str | None
    as_of: date
    threshold_days: int
    dry_run: bool
    holdings: int
    quantity: int
    value_cents: int
    movements: tuple[str, ...]

    def payload(self) -> dict[str, object]:
        return {
            "run_id": self.run_id,
            "as_of": to_iso_date(self.as_of),
            "threshold_days": self.threshold_days,
            "dry_run": self.dry_run,
            "holdings": self.holdings,
            "quantity": self.quantity,
            "value_cents": self.value_cents,
            "movements": list(self.movements),
        }


def run(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    as_of: date,
    dry_run: bool,
) -> AgedLossOutcome:
    """Charge or preview the write-off of every holding older than the window."""
    require_capability(actor, Capability.APPLY_AGED_LOSS)
    periods.require_not_future(clock, as_of, code="aged_loss.in_future", subject="write-off")
    threshold_days = settings.aged_loss_days(connection)
    cutoff = as_of - timedelta(days=threshold_days)
    aged = (
        _preview(connection, cutoff=cutoff, on=as_of)
        if dry_run
        else _aged_holdings(connection, cutoff=cutoff, on=as_of)
    )
    quantity = sum(lot.quantity for lot in aged)
    value_cents = sum(lot.value_cents for lot in aged)
    movements: list[str] = []
    if not dry_run:
        for lot in aged:
            serials = _aged_serials(connection, lot)
            movement = write_off(
                connection,
                clock,
                actor=actor,
                type_reference=lot.type_id,
                party_reference=lot.party_id,
                occurred_on=as_of,
                quantity=None if serials else lot.quantity,
                serials=serials,
                reference=f"aged {threshold_days} days",
                allow_duplicate=True,  # The run only writes off remaining lots.
            )
            movements.append(movement.id)
    run_id = None
    if not dry_run:
        run_id = next_identifier(connection, AGED_RUN)
        connection.execute(
            """
            INSERT INTO aged_loss_runs
                (id, as_of, threshold_days, dry_run, holdings_touched, quantity, value_cents,
                 actor_id, recorded_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                to_iso_date(as_of),
                threshold_days,
                1 if dry_run else 0,
                len(aged),
                quantity,
                value_cents,
                actor.id,
                to_timestamp(clock.now()),
            ),
        )
    return AgedLossOutcome(
        run_id=run_id,
        as_of=as_of,
        threshold_days=threshold_days,
        dry_run=dry_run,
        holdings=len(aged),
        quantity=quantity,
        value_cents=value_cents,
        movements=tuple(movements),
    )


def _preview(connection: sqlite3.Connection, *, cutoff: date, on: date) -> list[AgedLot]:
    """Rebuild the historical exposure even if the stock came back later."""
    totals: dict[tuple[str, str], AgedLot] = {}
    for lot in outstanding_as_of(connection, on=on):
        if lot.issued_on <= cutoff:
            key = (lot.party_id, lot.type_id)
            old = totals.get(key, AgedLot(*key, 0, 0))
            totals[key] = AgedLot(
                *key, old.quantity + lot.quantity_outstanding, old.value_cents + lot.value_cents()
            )
    return list(totals.values())


def _aged_holdings(connection: sqlite3.Connection, *, cutoff: date, on: date) -> list[AgedLot]:
    """Outstanding lots issued on or before the cutoff, grouped per party and type."""
    rows = connection.execute(
        """
        SELECT party_id, type_id, SUM(quantity_outstanding) AS quantity,
               SUM(quantity_outstanding * rate_cents) AS value_cents
        FROM deposit_holdings
        WHERE quantity_outstanding > 0 AND issued_on <= :cutoff AND acquired_on <= :on
        GROUP BY party_id, type_id
        ORDER BY party_id, type_id
        """,
        {"cutoff": to_iso_date(cutoff), "on": to_iso_date(on)},
    ).fetchall()
    return [
        AgedLot(
            party_id=str(row["party_id"]),
            type_id=str(row["type_id"]),
            quantity=int(row["quantity"]),
            value_cents=int(row["value_cents"]),
        )
        for row in rows
    ]


def _aged_serials(connection: sqlite3.Connection, lot: AgedLot) -> tuple[str, ...]:
    """Use the oldest units still in custody. A serial must leave custody exactly once."""
    if require_type(connection, lot.type_id).tracking is Tracking.POOLED:
        return ()
    rows = connection.execute(
        """SELECT c.serial FROM containers AS c
           JOIN movement_containers AS mc ON mc.container_id = c.id
           JOIN movements AS m ON m.id = mc.movement_id
           WHERE c.type_id = ? AND c.holder_party_id = ? AND c.state IN ('issued','in_transit')
             AND m.to_party_id = c.holder_party_id
           GROUP BY c.id ORDER BY MAX(m.occurred_on), c.id LIMIT ?""",
        (lot.type_id, lot.party_id, lot.quantity),
    ).fetchall()
    if len(rows) != lot.quantity:
        raise RuleViolation("check serial custody before writing off", code="aged_loss.custody")
    return tuple(str(row[0]) for row in rows)
