"""Who signed off what in a period.

Two people should never be the only ones who ever press the buttons, and a supervisor who
posts every count and closes every month is a control the auditor will ask about. This
reads the period's sign-offs per actor: what they posted, generated, closed and reopened.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date

SIGNOFFS = (
    (
        "counts posted",
        "SELECT posted_by, COUNT(*) FROM count_sessions "
        "WHERE posted_at IS NOT NULL AND date(posted_at) BETWEEN :since AND :until "
        "GROUP BY posted_by",
    ),
    (
        "statements issued",
        "SELECT generated_by, COUNT(*) FROM statements "
        "WHERE date(generated_at) BETWEEN :since AND :until GROUP BY generated_by",
    ),
    (
        "periods closed",
        "SELECT closed_by, COUNT(*) FROM closed_periods "
        "WHERE date(closed_at) BETWEEN :since AND :until GROUP BY closed_by",
    ),
    (
        "periods reopened",
        "SELECT reopened_by, COUNT(*) FROM closed_periods "
        "WHERE reopened_at IS NOT NULL AND date(reopened_at) BETWEEN :since AND :until "
        "GROUP BY reopened_by",
    ),
    (
        "write-offs run",
        "SELECT actor_id, COUNT(*) FROM aged_loss_runs "
        "WHERE dry_run=0 AND date(recorded_at) BETWEEN :since AND :until GROUP BY actor_id",
    ),
)


@dataclass(frozen=True)
class ActorSignoff:
    """One actor and what they signed off in the period."""

    actor_name: str
    role: str
    counts: dict[str, int]

    @property
    def total(self) -> int:
        """Everything the actor signed off."""
        return sum(self.counts.values())

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "actor": self.actor_name,
            "role": self.role,
            "signoffs": dict(self.counts),
            "total": self.total,
        }


def signoff_trail(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[ActorSignoff, ...]:
    """Every actor who signed something off in the period, the busiest first."""
    bounds = {"since": to_iso_date(since), "until": to_iso_date(until)}
    people = {
        str(row[0]): (str(row[1]), str(row[2]))
        for row in connection.execute("SELECT id, name, role FROM actors").fetchall()
    }
    tally: dict[str, dict[str, int]] = {}
    for label, statement in SIGNOFFS:
        for actor_id, count in connection.execute(statement, bounds).fetchall():
            tally.setdefault(str(actor_id), {})[label] = int(count)
    out = [
        ActorSignoff(
            actor_name=people.get(actor_id, (actor_id, "unknown"))[0],
            role=people.get(actor_id, (actor_id, "unknown"))[1],
            counts=counts,
        )
        for actor_id, counts in tally.items()
    ]
    out.sort(key=lambda item: (-item.total, item.actor_name))
    return tuple(out)
