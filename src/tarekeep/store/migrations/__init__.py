"""Append-only schema migrations, one module per version.

Each version is an immutable bundle of statements in its own module, and this file
is the chain that orders them. The chain is validated before anything runs:
versions must be unique and contiguous from one, so a merge that loses a migration
fails loudly instead of leaving a database half-described. Applied versions are
recorded in ``schema_migrations`` inside the same transaction as their statements.
"""

from __future__ import annotations

import sqlite3

from tarekeep.clock import Clock, to_timestamp
from tarekeep.errors import StoreError
from tarekeep.store.migration import Migration
from tarekeep.store.migrations.v0001_core_registry import MIGRATION as V0001
from tarekeep.store.migrations.v0002_movements_and_holdings import MIGRATION as V0002
from tarekeep.store.migrations.v0003_pooled_balances import MIGRATION as V0003
from tarekeep.store.migrations.v0004_statements import MIGRATION as V0004
from tarekeep.store.migrations.v0005_settings_and_aged_loss import MIGRATION as V0005
from tarekeep.store.migrations.v0006_cycle_counts import MIGRATION as V0006
from tarekeep.store.migrations.v0007_party_deposit_limits import MIGRATION as V0007
from tarekeep.store.migrations.v0008_adjustment_direction import MIGRATION as V0008
from tarekeep.store.migrations.v0009_closed_periods import MIGRATION as V0009
from tarekeep.store.migrations.v0010_reservations import MIGRATION as V0010
from tarekeep.store.migrations.v0011_party_rates import MIGRATION as V0011
from tarekeep.store.migrations.v0012_statement_disputes import MIGRATION as V0012
from tarekeep.store.migrations.v0013_dispute_correction import MIGRATION as V0013
from tarekeep.store.migrations.v0014_deposit_settlements import MIGRATION as V0014
from tarekeep.store.migrations.v0015_lot_acquisition import MIGRATION as V0015
from tarekeep.store.migrations.v0016_settlement_reversal import MIGRATION as V0016
from tarekeep.store.migrations.v0017_party_deposit_limits import MIGRATION as V0017
from tarekeep.store.migrations.v0018_cap_reason import MIGRATION as V0018
from tarekeep.store.migrations.v0019_rate_reason import MIGRATION as V0019
from tarekeep.store.migrations.v0020_payout_runs import MIGRATION as V0020
from tarekeep.store.migrations.v0021_cap_override import MIGRATION as V0021
from tarekeep.store.migrations.v0022_movement_reversals import MIGRATION as V0022
from tarekeep.store.migrations.v0023_party_contact import MIGRATION as V0023
from tarekeep.store.migrations.v0024_container_note import MIGRATION as V0024
from tarekeep.store.migrations.v0025_party_address import MIGRATION as V0025
from tarekeep.store.migrations.v0026_statement_deliveries import MIGRATION as V0026
from tarekeep.store.migrations.v0027_settlement_method import MIGRATION as V0027
from tarekeep.store.migrations.v0028_type_note import MIGRATION as V0028
from tarekeep.store.migrations.v0029_party_tags import MIGRATION as V0029
from tarekeep.store.migrations.v0030_deposit_forfeitures import MIGRATION as V0030
from tarekeep.store.migrations.v0031_stock_and_promises import MIGRATION as V0031
from tarekeep.store.migrations.v0032_merged_records import MIGRATION as V0032

__all__ = ["MIGRATIONS", "Migration", "applied_versions", "apply_migrations", "validate_chain"]

# The order is the list: a new version is appended here and nowhere else.
MIGRATIONS: tuple[Migration, ...] = (
    V0001,
    V0002,
    V0003,
    V0004,
    V0005,
    V0006,
    V0007,
    V0008,
    V0009,
    V0010,
    V0011,
    V0012,
    V0013,
    V0014,
    V0015,
    V0016,
    V0017,
    V0018,
    V0019,
    V0020,
    V0021,
    V0022,
    V0023,
    V0024,
    V0025,
    V0026,
    V0027,
    V0028,
    V0029,
    V0030,
    V0031,
    V0032,
)


def validate_chain(migrations: tuple[Migration, ...]) -> None:
    """Refuse a migration tuple that is out of order, duplicated or gapped."""
    versions = [migration.version for migration in migrations]
    if versions != list(range(1, len(migrations) + 1)):
        raise StoreError(
            "migration versions must be unique and contiguous from one",
            code="store.bad_migration_chain",
            versions=versions,
        )


def ensure_registry(connection: sqlite3.Connection) -> None:
    """Create the applied-migrations registry when it does not exist yet."""
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            applied_at TEXT NOT NULL,
            checksum TEXT
        )
        """
    )


def require_unchanged(
    connection: sqlite3.Connection, migrations: tuple[Migration, ...] = MIGRATIONS
) -> None:
    """Refuse a database whose applied migrations no longer match this build.

    A recorded checksum that disagrees means the migration file was edited after it
    ran, so this build and that database describe the same version with different
    schemas. A row with no checksum predates the column: it is recorded now, because
    the only honest alternative is refusing every ledger written before today.
    """
    ensure_registry(connection)
    rows = connection.execute(
        "SELECT version, checksum FROM schema_migrations ORDER BY version"
    ).fetchall()
    known = {migration.version: migration for migration in migrations}
    for row in rows:
        version = int(row["version"])
        migration = known.get(version)
        if migration is None:
            continue  # a version ahead of this build is refused by apply_migrations
        recorded = row["checksum"]
        if recorded is None:
            connection.execute(
                "UPDATE schema_migrations SET checksum = ? WHERE version = ?",
                (migration.checksum, version),
            )
            continue
        if str(recorded) != migration.checksum:
            raise StoreError(
                f"migration {version} ({migration.name}) was edited after it was applied",
                code="store.migration_changed",
                version=version,
                name=migration.name,
            )


def applied_versions(connection: sqlite3.Connection) -> list[int]:
    """The migration versions already recorded in this database."""
    ensure_registry(connection)
    cursor = connection.execute("SELECT version FROM schema_migrations ORDER BY version")
    return [int(row[0]) for row in cursor.fetchall()]


def apply_migrations(
    connection: sqlite3.Connection,
    clock: Clock,
    migrations: tuple[Migration, ...] = MIGRATIONS,
) -> list[int]:
    """Apply every pending migration in order and return the versions applied.

    A database recorded ahead of this build is refused rather than opened: a
    newer schema read by older code is how silent data damage starts.
    """
    validate_chain(migrations)
    require_unchanged(connection, migrations)
    known = {migration.version for migration in migrations}
    applied = applied_versions(connection)
    unknown = [version for version in applied if version not in known]
    if unknown:
        raise StoreError(
            "database schema is newer than this build",
            code="store.schema_ahead",
            versions=unknown,
        )
    pending = [migration for migration in migrations if migration.version not in applied]
    for migration in pending:
        connection.execute("SAVEPOINT migration")
        try:
            for statement in migration.statements:
                connection.execute(statement)
            connection.execute(
                "INSERT INTO schema_migrations (version, name, applied_at, checksum) "
                "VALUES (?, ?, ?, ?)",
                (migration.version, migration.name, to_timestamp(clock.now()), migration.checksum),
            )
        except sqlite3.Error as exc:
            connection.execute("ROLLBACK TO SAVEPOINT migration")
            connection.execute("RELEASE SAVEPOINT migration")
            raise StoreError(
                f"migration {migration.version} ({migration.name}) failed",
                code="store.migration_failed",
                version=migration.version,
                reason=str(exc),
            ) from exc
        connection.execute("RELEASE SAVEPOINT migration")
    return [migration.version for migration in pending]
