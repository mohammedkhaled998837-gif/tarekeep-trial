"""Folding two records of one customer into the one that survives.

Two records for one customer happen: a docket was keyed to "HSN" and the next one to
"HASSAN". A merge moves the history of the one onto the other and leaves the first
closed, so its code still resolves on old paperwork.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from tarekeep.clock import Clock
from tarekeep.domain import audit
from tarekeep.domain.party_admin import clearance
from tarekeep.domain.party_lookup import require_party
from tarekeep.domain.permissions import require_capability
from tarekeep.domain.settlement_queries import cash_held
from tarekeep.errors import InputError, RuleViolation, TarekeepError
from tarekeep.money import format_cents
from tarekeep.spec.enums import Capability
from tarekeep.spec.models import Actor, Party

# Every column that names a party and follows the merge, or the two records stay two
# records in every report that reads one of these. A cap stays where it was set: the
# surviving record has its own, and a second history mixed into it would say another.
_PARTY_COLUMNS = (
    ("movements", "from_party_id"),
    ("movements", "to_party_id"),
    ("containers", "holder_party_id"),
    ("deposit_holdings", "party_id"),
    ("pool_balances", "party_id"),
    ("statements", "party_id"),
    ("count_sessions", "location_party_id"),
    ("reservations", "party_id"),
    ("party_rates", "party_id"),
    ("settlements", "party_id"),
)


@dataclass(frozen=True)
class MergePreview:
    """What a merge would move, before any of it moves."""

    source: str
    target: str
    moves: tuple[tuple[str, int], ...]
    blocked: str | None
    clearance: tuple[str, ...] = ()

    def payload(self) -> dict[str, object]:
        """The preview as the JSON surface shows it."""
        return {
            "source": self.source,
            "target": self.target,
            "moves": [{"what": what, "rows": rows} for what, rows in self.moves],
            "total": sum(rows for _, rows in self.moves),
            "blocked": self.blocked,
            "clearance": list(self.clearance),
        }


@dataclass(frozen=True)
class _Refusal:
    """Why a merge can't go ahead: the error, its short form and the way out."""

    error: TarekeepError
    summary: str
    steps: tuple[str, ...] = ()


def _refusal(connection: sqlite3.Connection, *, source: Party, target: Party) -> _Refusal | None:
    """The first thing that stands in the way, for the dry run and for the merge itself."""
    if source.id == target.id:
        summary = "a party cannot be merged into itself"
        return _Refusal(InputError(summary, code="party.merge_same", party=source.code), summary)
    if not target.active:
        error: TarekeepError = RuleViolation(
            f"party {target.code} is not active, so it cannot be the one that survives. "
            f"Use parties activate {target.code} first",
            code="party.merge_target_inactive",
            party=target.code,
        )
        return _Refusal(
            error, f"party {target.code} is not active", (f"parties activate {target.code}",)
        )
    if source.role is not target.role:
        summary = (
            f"{source.code} is a {source.role.value} and {target.code} is a {target.role.value}, "
            "so they are not two records of one party"
        )
        return _Refusal(
            RuleViolation(summary, code="party.merge_roles_differ", party=source.code), summary
        )
    return _open_account(connection, source)


def _open_account(connection: sqlite3.Connection, source: Party) -> _Refusal | None:
    """What the source still has open: stock, money, a promise, a statement or a count."""

    def total(sql: str) -> int:
        return int(connection.execute(sql, (source.id,)).fetchone()[0])

    outstanding = total(
        "SELECT COALESCE(SUM(quantity_outstanding), 0) FROM deposit_holdings WHERE party_id = ?"
    )
    pooled = total("SELECT COALESCE(SUM(quantity), 0) FROM pool_balances WHERE party_id = ?")
    promised = total(
        "SELECT COALESCE(SUM(quantity), 0) FROM reservations WHERE party_id = ? AND status = 'open'"
    )
    cash = cash_held(connection, party_id=source.id)
    steps = [step for step in clearance(connection, source, cash).splitlines() if step]
    if outstanding or pooled or cash or promised or steps:
        listed = "\n".join(steps)
        error = RuleViolation(
            f"party {source.code} still has {outstanding} container(s) out, {pooled} pooled, "
            f"{promised} promised and {format_cents(cash)} of cash. Clear in order:\n{listed}",
            code="party.merge_has_balance",
            party=source.code,
            containers=outstanding,
            pooled=pooled,
            promised=promised,
            cash_cents=cash,
        )
        summary = (
            f"party {source.code} still has {outstanding} container(s) out"
            if outstanding
            else f"party {source.code} still has an open account"
        )
        return _Refusal(error, summary, tuple(steps))
    # A count reads the stock of the record it was opened for, and it would be posted
    # against the stock of the other one.
    count = connection.execute(
        "SELECT id FROM count_sessions WHERE location_party_id = ? "
        "AND status IN ('open', 'closed') LIMIT 1",
        (source.id,),
    ).fetchone()
    if count is None:
        return None
    summary = f"count {count['id']} at {source.code} is not posted"
    step = f'counts cancel {count["id"]} --reason "merged into another record"'
    return _Refusal(
        RuleViolation(
            f"{summary}. A second signer can use {step}",
            code="party.merge_open_count",
            party=source.code,
            session=str(count["id"]),
        ),
        summary,
        (step,),
    )


def _rows_to_move(table: str, column: str) -> str:
    """The rows of one table that follow the source onto the target.

    Where both have an agreed price for a type, the surviving record keeps its own and the
    other one stays readable on the closed record. Every lot carries its own price, so no
    figure depends on it.
    """
    moving = f"FROM {table} WHERE {column} = :source"
    if table == "party_rates":
        moving += (
            " AND container_type_id NOT IN"
            " (SELECT container_type_id FROM party_rates WHERE party_id = :target)"
        )
    return moving


def preview_merge(
    connection: sqlite3.Connection, *, source_reference: str, target_reference: str
) -> MergePreview:
    """Count what a merge would move, and say whether it would be refused.

    A merge is not reversible from the tool, so it is worth seeing the size of it first: a
    source with four hundred movements is a different decision from one with two.
    """
    source = require_party(connection, source_reference)
    target = require_party(connection, target_reference)
    sides = {"source": source.id, "target": target.id}
    moves: list[tuple[str, int]] = []
    for table, column in _PARTY_COLUMNS:
        rows = int(
            connection.execute(f"SELECT COUNT(*) {_rows_to_move(table, column)}", sides).fetchone()[
                0
            ]
        )
        if rows:
            moves.append((f"{table}.{column}", rows))
    refusal = _refusal(connection, source=source, target=target)
    return MergePreview(
        source=source.code,
        target=target.code,
        moves=tuple(moves),
        blocked=None if refusal is None else refusal.summary,
        clearance=() if refusal is None else refusal.steps,
    )


def merge_parties(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    source_reference: str,
    target_reference: str,
) -> Party:
    """Fold one party record into another and leave the source closed.

    Merging moves every row that names the source onto the target and then deactivates
    the source, so its code still resolves on old paperwork.

    The merge is refused while the source still holds anything - containers, pooled stock,
    cash or a promise - because those have to be settled against the right record first,
    and a merge is not the place to guess which one that is.
    """
    require_capability(actor, Capability.MANAGE_MASTER_DATA)
    source = require_party(connection, source_reference)
    target = require_party(connection, target_reference)
    refusal = _refusal(connection, source=source, target=target)
    if refusal is not None:
        raise refusal.error
    sides = {"source": source.id, "target": target.id}
    for table, column in _PARTY_COLUMNS:
        if table == "pool_balances":
            _add_pooled_balances(connection, sides)
            continue
        if table == "settlements":
            # One run may have refunded both records, and each refund stays what it was.
            connection.execute(
                "UPDATE settlements SET merged_from = COALESCE(merged_from, :source) "
                "WHERE party_id = :source",
                sides,
            )
        connection.execute(
            f"UPDATE {table} SET {column} = :target WHERE rowid IN "
            f"(SELECT rowid {_rows_to_move(table, column)})",
            sides,
        )
    connection.execute("UPDATE parties SET active = 0 WHERE id = ?", (source.id,))
    merged = require_party(connection, target.id)
    audit.record(
        connection,
        clock,
        actor=actor,
        action="party.merge",
        entity_type="party",
        entity_id=target.id,
        before={"source": source.payload(), "target": target.payload()},
        after=merged.payload(),
    )
    return merged


def _add_pooled_balances(connection: sqlite3.Connection, sides: dict[str, str]) -> None:
    """A balance is one row for a type and a place, so two rows become their sum."""
    connection.execute(
        """
        INSERT INTO pool_balances (type_id, party_id, quantity)
        SELECT type_id, :target, quantity FROM pool_balances WHERE party_id = :source
        ON CONFLICT (type_id, IFNULL(party_id, ''))
        DO UPDATE SET quantity = quantity + excluded.quantity
        """,
        sides,
    )
    connection.execute("DELETE FROM pool_balances WHERE party_id = :source", sides)
