"""The page that offers a customer their money back.

Money the depot holds with nothing of the customer's out is the easiest goodwill in the ledger and
the hardest to give away, because nobody writes the letter. This writes it: what is held, how long
it has been held, and what the customer has to do to get it, so a refund waits for a signature
rather than for a phone call nobody made.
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
)
from tarekeep.domain.refund_ready import refund_ready
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@dataclass(frozen=True)
class OfferFacts:
    """What the depot is offering one customer."""

    held_cents: int
    days_waiting: int | None

    def payload(self) -> dict[str, object]:
        """The offer as the JSON surface shows it."""
        return {"held_cents": self.held_cents, "days_waiting": self.days_waiting}


def refund_offer(
    connection: sqlite3.Connection,
    *,
    party_code: str,
    party_name: str,
    on: date,
) -> tuple[str, OfferFacts]:
    """The offer for one customer, and the money it names."""
    found = next(
        (item for item in refund_ready(connection, on=on) if item.party_code == party_code), None
    )
    if found is None or found.held_cents <= 0:
        raise InputError(
            f"nothing of {party_code}'s is waiting to go back",
            code="refund.none_due",
            party=party_code,
        )
    facts = OfferFacts(held_cents=found.held_cents, days_waiting=found.days_waiting(on))
    waiting = (
        f"{facts.days_waiting} day(s) since anything last moved on the account"
        if facts.days_waiting is not None
        else "no movement on the account yet"
    )
    body: list[str] = [
        paragraph(f"{party_name} ({party_code})"),
        heading_line("Your deposit"),
        *detail_list(
            [
                ("Day", on.isoformat()),
                ("Held", format_cents(facts.held_cents)),
                ("Waiting", waiting),
            ]
        ),
        paragraph(
            "Everything of ours that was out with you is back, so this deposit is yours to take. "
            "Tell us how you would like it paid and we will send it on the next run."
        ),
    ]
    return page(title=f"Deposit held {party_code}", heading="Your deposit", lines=body), facts
