"""The page the shift leaves for the next one.

A handover is read standing up, in a minute: what moved, what money came in, what wants a
phone call. The reports answer those questions one at a time; this puts the three on one page
so the shift change needs one sheet rather than five commands.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.letter_render import (
    detail_list,
    heading_line,
    page,
    paragraph,
    rows_table,
)
from tarekeep.domain.movement_records import came_back, live_movement
from tarekeep.domain.settlement_queries import live_collected, live_refunded
from tarekeep.money import format_cents


@dataclass(frozen=True)
class HandoverFacts:
    """What one day came to."""

    on: date
    movements: int
    containers_out: int
    containers_back: int
    collected_cents: int
    refunded_cents: int
    lapsed_promises: int


def _facts(connection: sqlite3.Connection, *, on: date) -> HandoverFacts:
    """The day's counts and money, read in one pass each."""
    day = on.isoformat()
    moved = connection.execute(
        f"""
        SELECT COUNT(*),
               COALESCE(SUM(CASE WHEN kind = 'issue' THEN quantity ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN {came_back("m", ":day")} THEN quantity ELSE 0 END), 0)
        FROM movements AS m WHERE occurred_on = :day AND {live_movement("m", ":day")}
        """,
        {"day": day},
    ).fetchone()
    money = connection.execute(
        f"""
        SELECT COALESCE(SUM(CASE WHEN {live_collected("settlements", ":day")}
                   THEN amount_cents ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN {live_refunded("settlements", ":day")}
                   THEN amount_cents ELSE 0 END), 0)
        FROM settlements WHERE occurred_on = :day
        """,
        {"day": day},
    ).fetchone()
    lapsed = connection.execute(
        "SELECT COUNT(*) FROM reservations WHERE status = 'expired' AND date(closed_at) = :day",
        {"day": day},
    ).fetchone()
    return HandoverFacts(
        on=on,
        movements=int(moved[0]),
        containers_out=int(moved[1]),
        containers_back=int(moved[2]),
        collected_cents=int(money[0]),
        refunded_cents=int(money[1]),
        lapsed_promises=int(lapsed[0]),
    )


def handover_sheet(
    connection: sqlite3.Connection, *, on: date, attention: list[tuple[str, str]]
) -> tuple[str, HandoverFacts]:
    """The page for one day, and the facts it states."""
    facts = _facts(connection, on=on)
    body: list[str] = [
        paragraph(on.isoformat()),
        heading_line("Shift handover"),
        paragraph("What moved, what money came in, and what wants a phone call."),
    ]
    body.extend(
        detail_list(
            [
                ("Movements recorded", str(facts.movements)),
                ("Containers out", str(facts.containers_out)),
                ("Containers back", str(facts.containers_back)),
                ("Deposit collected", format_cents(facts.collected_cents)),
                ("Deposit refunded", format_cents(facts.refunded_cents)),
                ("Promises lapsed", str(facts.lapsed_promises)),
            ]
        )
    )
    body.append(heading_line("Wants attention"))
    if attention:
        body.extend(rows_table(("WHAT", "DETAIL"), [(what, detail) for what, detail in attention]))
    else:
        body.append(paragraph("Nothing is waiting on the next shift."))
    body.append(paragraph("Handed over by ______________________  Taken by ______________________"))
    title = f"Handover - {on.isoformat()}"
    return page(title=title, heading="Shift handover", lines=body), facts
