"""Schema version 2: movements and holdings."""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=2,
    name="movements_and_holdings",
    statements=(
        """
            CREATE TABLE movements (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                type_id TEXT NOT NULL REFERENCES container_types (id),
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                from_party_id TEXT REFERENCES parties (id),
                to_party_id TEXT REFERENCES parties (id),
                occurred_on TEXT NOT NULL,
                reference TEXT,
                note TEXT,
                actor_id TEXT NOT NULL REFERENCES actors (id),
                recorded_at TEXT NOT NULL
            )
            """,
        "CREATE INDEX movements_by_type_date ON movements (type_id, occurred_on)",
        "CREATE INDEX movements_by_to_party ON movements (to_party_id, occurred_on)",
        "CREATE INDEX movements_by_from_party ON movements (from_party_id, occurred_on)",
        """
            CREATE TABLE movement_containers (
                movement_id TEXT NOT NULL REFERENCES movements (id),
                container_id TEXT NOT NULL REFERENCES containers (id),
                PRIMARY KEY (movement_id, container_id)
            )
            """,
        "CREATE INDEX movement_containers_by_container ON movement_containers (container_id)",
        """
            CREATE TABLE deposit_holdings (
                id TEXT PRIMARY KEY,
                party_id TEXT NOT NULL REFERENCES parties (id),
                type_id TEXT NOT NULL REFERENCES container_types (id),
                issue_movement_id TEXT NOT NULL REFERENCES movements (id),
                rate_cents INTEGER NOT NULL CHECK (rate_cents >= 0),
                quantity_issued INTEGER NOT NULL CHECK (quantity_issued > 0),
                quantity_outstanding INTEGER NOT NULL CHECK (quantity_outstanding >= 0),
                issued_on TEXT NOT NULL,
                closed_on TEXT
            )
            """,
        """
            CREATE INDEX holdings_by_party_type
            ON deposit_holdings (party_id, type_id, issued_on)
            """,
        """
            CREATE TABLE holding_consumptions (
                holding_id TEXT NOT NULL REFERENCES deposit_holdings (id),
                movement_id TEXT NOT NULL REFERENCES movements (id),
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                PRIMARY KEY (holding_id, movement_id)
            )
            """,
    ),
)
