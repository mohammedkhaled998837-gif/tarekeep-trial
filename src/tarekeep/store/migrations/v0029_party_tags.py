"""Schema version 29: labels an operator puts on a customer.

The customer list is in code order because a docket is read by code. It says nothing about
who is a wholesaler, who only comes in during Ramadan, or who is on stop until they pay.
A tag is that label: free text, more than one per party, and removable when it stops being
true.
"""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=29,
    name="party_tags",
    statements=(
        """
            CREATE TABLE party_tags (
                party_id TEXT NOT NULL REFERENCES parties (id),
                tag TEXT NOT NULL,
                added_at TEXT NOT NULL,
                added_by TEXT NOT NULL REFERENCES actors (id),
                PRIMARY KEY (party_id, tag)
            )
            """,
        """
            CREATE INDEX party_tags_by_tag
            ON party_tags (tag, party_id)
            """,
    ),
)
