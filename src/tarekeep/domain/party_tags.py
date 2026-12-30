"""Labels on a customer: who is a wholesaler, who is on stop, who only comes in Ramadan.

A tag is not a role and it is not a note. The role decides what the ledger will let a party
do; the note is prose about the party. A tag is a word the operator groups by, so the list
can be narrowed to "everyone on stop" without reading forty records.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from tarekeep.clock import Clock, to_timestamp
from tarekeep.domain import audit
from tarekeep.domain.party_lookup import require_party
from tarekeep.domain.permissions import require_capability
from tarekeep.errors import InputError, NotFoundError
from tarekeep.spec.enums import Capability
from tarekeep.spec.models import Actor

MAX_TAG_LENGTH = 24


@dataclass(frozen=True)
class Tag:
    """One label on one party, with when it was put there."""

    party_code: str
    tag: str
    added_at: str

    def payload(self) -> dict[str, object]:
        """The tag as the JSON surface shows it."""
        return {"party": self.party_code, "tag": self.tag, "added_at": self.added_at}


def clean_tag(raw: str) -> str:
    """A tag is one short word or phrase, stored lowercased so two spellings are one tag."""
    text = " ".join(raw.split()).lower()
    if not text:
        raise InputError("a tag cannot be empty", code="tag.empty")
    if len(text) > MAX_TAG_LENGTH:
        raise InputError(
            f"a tag must be at most {MAX_TAG_LENGTH} characters",
            code="input.text_too_long",
            field="tag",
            length=len(text),
        )
    return text


def add_tag(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    reference: str,
    tag: str,
) -> Tag:
    """Put a label on a party, once."""
    require_capability(actor, Capability.MANAGE_MASTER_DATA)
    party = require_party(connection, reference)
    cleaned = clean_tag(tag)
    existing = connection.execute(
        "SELECT added_at FROM party_tags WHERE party_id = ? AND tag = ?", (party.id, cleaned)
    ).fetchone()
    if existing is not None:
        return Tag(party_code=party.code, tag=cleaned, added_at=str(existing[0]))
    now = to_timestamp(clock.now())
    connection.execute(
        "INSERT INTO party_tags (party_id, tag, added_at, added_by) VALUES (?, ?, ?, ?)",
        (party.id, cleaned, now, actor.id),
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="party.tag",
        entity_type="party",
        entity_id=party.id,
        after={"tag": cleaned},
    )
    return Tag(party_code=party.code, tag=cleaned, added_at=now)


def remove_tag(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    reference: str,
    tag: str,
) -> Tag:
    """Take a label off a party, refusing one that was never there."""
    require_capability(actor, Capability.MANAGE_MASTER_DATA)
    party = require_party(connection, reference)
    cleaned = clean_tag(tag)
    existing = connection.execute(
        "SELECT added_at FROM party_tags WHERE party_id = ? AND tag = ?", (party.id, cleaned)
    ).fetchone()
    if existing is None:
        raise NotFoundError(
            f"{party.code} is not tagged {cleaned!r}",
            code="tag.unknown",
            party=party.code,
            tag=cleaned,
        )
    connection.execute("DELETE FROM party_tags WHERE party_id = ? AND tag = ?", (party.id, cleaned))
    audit.record(
        connection,
        clock,
        actor=actor,
        action="party.untag",
        entity_type="party",
        entity_id=party.id,
        before={"tag": cleaned},
    )
    return Tag(party_code=party.code, tag=cleaned, added_at=str(existing[0]))


def tags_for(connection: sqlite3.Connection, *, party_id: str) -> list[Tag]:
    """Every label on one party, in the order they were added."""
    rows = connection.execute(
        """
        SELECT p.code, t.tag, t.added_at
        FROM party_tags AS t
        JOIN parties AS p ON p.id = t.party_id
        WHERE t.party_id = ?
        ORDER BY t.added_at, t.tag
        """,
        (party_id,),
    ).fetchall()
    return [Tag(party_code=str(row[0]), tag=str(row[1]), added_at=str(row[2])) for row in rows]


def all_tags(connection: sqlite3.Connection) -> list[tuple[str, int]]:
    """Every tag in use with how many parties carry it, busiest first."""
    rows = connection.execute(
        """
        SELECT t.tag, COUNT(*) AS parties
        FROM party_tags AS t
        JOIN parties AS p ON p.id = t.party_id AND p.active = 1
        GROUP BY t.tag
        ORDER BY parties DESC, t.tag
        """
    ).fetchall()
    return [(str(row[0]), int(row[1])) for row in rows]
