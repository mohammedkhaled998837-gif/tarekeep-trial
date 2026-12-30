"""Schema version 1: core registry."""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=1,
    name="core_registry",
    statements=(
        """
            CREATE TABLE sequences (
                prefix TEXT PRIMARY KEY,
                next_value INTEGER NOT NULL CHECK (next_value >= 1)
            )
            """,
        """
            CREATE TABLE actors (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                role TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
                created_at TEXT NOT NULL
            )
            """,
        """
            CREATE TABLE parties (
                id TEXT PRIMARY KEY,
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                role TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
                created_at TEXT NOT NULL,
                created_by TEXT NOT NULL REFERENCES actors (id)
            )
            """,
        """
            CREATE TABLE container_types (
                id TEXT PRIMARY KEY,
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                tracking TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
                created_at TEXT NOT NULL,
                created_by TEXT NOT NULL REFERENCES actors (id)
            )
            """,
        """
            CREATE TABLE deposit_rates (
                id TEXT PRIMARY KEY,
                container_type_id TEXT NOT NULL REFERENCES container_types (id),
                deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
                effective_from TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                recorded_by TEXT NOT NULL REFERENCES actors (id),
                UNIQUE (container_type_id, effective_from)
            )
            """,
        """
            CREATE TABLE containers (
                id TEXT PRIMARY KEY,
                serial TEXT NOT NULL UNIQUE,
                type_id TEXT NOT NULL REFERENCES container_types (id),
                state TEXT NOT NULL,
                holder_party_id TEXT REFERENCES parties (id),
                acquired_on TEXT NOT NULL,
                retired_on TEXT,
                created_at TEXT NOT NULL,
                created_by TEXT NOT NULL REFERENCES actors (id)
            )
            """,
        "CREATE INDEX containers_by_type_state ON containers (type_id, state)",
        "CREATE INDEX containers_by_holder ON containers (holder_party_id)",
        """
            CREATE TABLE audit_events (
                position INTEGER PRIMARY KEY AUTOINCREMENT,
                at TEXT NOT NULL,
                actor_id TEXT NOT NULL REFERENCES actors (id),
                action TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                before_json TEXT,
                after_json TEXT
            )
            """,
        "CREATE INDEX audit_by_entity ON audit_events (entity_type, entity_id)",
        "CREATE INDEX audit_by_at ON audit_events (at)",
    ),
)
