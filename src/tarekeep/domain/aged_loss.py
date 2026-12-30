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
from tarekeep.domain import movement_records, periods, settings
from tarekeep.domain.holdings import consume
from tarekeep.domain.permissions import require_capability
from tarekeep.identifiers import AGED_RUN
from tarekeep.spec.enums import Capability, MovementKind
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

    run_id: str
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
    aged = _aged_holdings(connection, cutoff=cutoff)
    quantity = sum(lot.quantity for lot in aged)
    value_cents = sum(lot.value_cents for lot in aged)
    movements: list[str] = []
    if not dry_run:
        for lot in aged:
            movement = movement_records.insert(
                connection,
                clock,
                actor=actor,
                kind=MovementKind.LOSS,
                type_id=lot.type_id,
                quantity=lot.quantity,
                from_party_id=lot.party_id,
                to_party_id=None,
                occurred_on=as_of,
                reference=f"aged {threshold_days} days",
                note=None,
            )
            consume(
                connection,
                party_id=lot.party_id,
                type_id=lot.type_id,
                quantity=lot.quantity,
                movement_id=movement.id,
                on=as_of,
            )
            movements.append(movement.id)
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


def _aged_holdings(connection: sqlite3.Connection, *, cutoff: date) -> list[AgedLot]:
    """Outstanding lots issued on or before the cutoff, grouped per party and type."""
    rows = connection.execute(
        """
        SELECT party_id, type_id, SUM(quantity_outstanding) AS quantity,
               SUM(quantity_outstanding * rate_cents) AS value_cents
        FROM deposit_holdings
        WHERE quantity_outstanding > 0 AND issued_on <= :cutoff
        GROUP BY party_id, type_id
        ORDER BY party_id, type_id
        """,
        {"cutoff": to_iso_date(cutoff)},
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
