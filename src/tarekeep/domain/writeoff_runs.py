"""Every deposit write-off run on the book.

The aged-loss command says what a write-off would charge; this says what was actually
charged, when, by whom, and at which window. An auditor reading a written-down balance wants
the run behind it rather than a movement nobody remembers entering.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class WriteoffRun:
    """One aged-loss run recorded on the book."""

    run_id: str
    as_of: date
    window_days: int
    preview: bool
    holdings: int
    quantity: int
    value_cents: int
    actor_name: str

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "run": self.run_id,
            "as_of": self.as_of.isoformat(),
            "window_days": self.window_days,
            "preview": self.preview,
            "holdings": self.holdings,
            "quantity": self.quantity,
            "value_cents": self.value_cents,
            "actor": self.actor_name,
        }


def writeoff_runs(connection: sqlite3.Connection) -> tuple[WriteoffRun, ...]:
    """Every write-off run, the newest first."""
    rows = connection.execute(
        """
        SELECT r.id, r.as_of, r.threshold_days, r.dry_run, r.holdings_touched,
               r.quantity, r.value_cents, a.name
        FROM aged_loss_runs AS r
        JOIN actors AS a ON a.id = r.actor_id
        WHERE r.dry_run=0
        ORDER BY r.as_of DESC, r.id DESC
        """
    ).fetchall()
    return tuple(
        WriteoffRun(
            run_id=str(row[0]),
            as_of=date.fromisoformat(str(row[1])),
            window_days=int(row[2]),
            preview=bool(row[3]),
            holdings=int(row[4]),
            quantity=int(row[5]),
            value_cents=int(row[6]),
            actor_name=str(row[7]),
        )
        for row in rows
    )
