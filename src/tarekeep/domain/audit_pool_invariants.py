"""Verify pooled stock at the yard, at parties and under inspection."""

from __future__ import annotations

import sqlite3
from datetime import date

from tarekeep.domain.audit_invariants import Check
from tarekeep.domain.holding_queries import pool_on_site_as_of
from tarekeep.domain.pooled_quarantine import inspection_stock
from tarekeep.spec.enums import Tracking


def pool_balances_hold_only_pooled_types(connection: sqlite3.Connection) -> Check:
    """A pool balance belongs to a type that is counted in a pool.

    A serial-tracked type is never held as a quantity, so a balance row against one counts
    stock that the register counts one by one, and the two totals can never agree.
    """
    rows = connection.execute(
        """
        SELECT t.code AS type_code, t.tracking AS tracking
        FROM pool_balances AS b
        JOIN container_types AS t ON t.id = b.type_id
        WHERE t.tracking != :pooled
        ORDER BY t.code
        """,
        {"pooled": Tracking.POOLED.value},
    ).fetchall()
    failures = tuple(
        f"{row['type_code']}: a pool balance for a {row['tracking']} type" for row in rows
    )
    total = connection.execute("SELECT count(*) FROM pool_balances").fetchone()[0]
    return Check(
        name="pool_balances_hold_only_pooled_types",
        description="every pool balance belongs to a pooled type",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def pool_balances_match_movements(connection: sqlite3.Connection) -> Check:
    """Each location's pooled balance equals the net effect of its movements."""
    expected = connection.execute(
        """
        WITH pooled AS (
            SELECT id FROM container_types WHERE tracking = 'pooled'
        ), deltas AS (
            SELECT type_id, party_id, SUM(delta) AS delta FROM (
                SELECT type_id, to_party_id AS party_id, quantity AS delta
                FROM movements WHERE kind = 'issue'
                UNION ALL
                SELECT type_id, from_party_id AS party_id, -quantity
                FROM movements WHERE kind = 'return'
                UNION ALL
                SELECT type_id, from_party_id AS party_id, -quantity
                FROM movements WHERE kind = 'transfer'
                UNION ALL
                SELECT type_id, to_party_id AS party_id, quantity
                FROM movements WHERE kind = 'transfer'
                UNION ALL
                SELECT type_id, from_party_id AS party_id, -quantity
                FROM movements WHERE kind IN ('loss', 'damage') AND from_party_id IS NOT NULL
            )
            GROUP BY type_id, party_id
        )
        SELECT b.type_id, b.party_id, b.quantity, COALESCE(d.delta, 0) AS delta
        FROM pool_balances AS b
        LEFT JOIN deltas AS d
          ON d.type_id = b.type_id AND IFNULL(d.party_id, '') = IFNULL(b.party_id, '')
        WHERE b.type_id IN (SELECT id FROM pooled)
        UNION ALL
        SELECT d.type_id, d.party_id, 0, d.delta
        FROM deltas AS d
        WHERE d.delta != 0
          AND d.type_id IN (SELECT id FROM pooled)
          AND NOT EXISTS (
            SELECT 1 FROM pool_balances AS b
            WHERE b.type_id = d.type_id
              AND IFNULL(b.party_id, '') = IFNULL(d.party_id, '')
          )
        """
    ).fetchall()
    failures: list[str] = []
    site = pool_on_site_as_of(connection, on=date.max)
    for row in expected:
        delta = site.pop(row["type_id"], 0) if row["party_id"] is None else int(row["delta"])
        if int(row["quantity"]) != delta:
            location = row["party_id"] or "site"
            failures.append(
                f"{row['type_id']} at {location}: balance {row['quantity']}, movements say {delta}"
            )
    failures.extend(f"{key} at site: missing balance {qty}" for key, qty in site.items() if qty)
    return Check(
        name="pool_balances_match_movements",
        description="every pooled balance equals the movements that produced it",
        passed=not failures,
        checked=len(expected),
        failures=tuple(failures),
    )


def pooled_balances_match_lots(connection: sqlite3.Connection) -> Check:
    """A party's pooled balance and its open lots are the same stock.

    The balance says how many crates are with a party; the lots say what the operator
    owes for them. A movement that moves one and not the other leaves two answers
    about the same crates, and every report built on either is then wrong.
    """
    rows = connection.execute(
        """
        SELECT p.code AS party_code, t.code AS type_code,
               COALESCE(b.quantity, 0) AS balance,
               COALESCE((
                   SELECT SUM(h.quantity_outstanding)
                   FROM deposit_holdings AS h
                   WHERE h.party_id = p.id AND h.type_id = t.id
               ), 0) AS lots
        FROM parties AS p
        CROSS JOIN container_types AS t
        LEFT JOIN pool_balances AS b ON b.party_id = p.id AND b.type_id = t.id
        WHERE t.tracking = 'pooled'
        """
    ).fetchall()
    failures = [
        f"{row['party_code']} {row['type_code']}: balance {row['balance']}, lots {row['lots']}"
        for row in rows
        if int(row["balance"]) != int(row["lots"])
    ]
    return Check(
        name="pooled_balances_match_lots",
        description="every party's pooled balance equals the deposit lots behind it",
        passed=not failures,
        checked=len(rows),
        failures=tuple(failures),
    )


def quarantine_balances(connection: sqlite3.Connection) -> Check:
    stock = inspection_stock(connection, on=date.max)
    failures = tuple(
        f"{key}: quarantine overdrawn on {item.shortage_day}"
        for key, item in stock.items()
        if item.shortage_day
    )
    return Check(
        name="quarantine_balances",
        description="inspection exits are covered on every day",
        passed=not failures,
        checked=len(stock),
        failures=failures,
    )
