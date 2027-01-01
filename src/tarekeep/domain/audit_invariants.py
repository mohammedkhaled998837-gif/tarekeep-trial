"""The invariants themselves, each asked of the stored rows.

Every rule in this tool rests on a few statements that must stay true: a movement
and the holding rows behind it agree, a container's state matches who holds it, a
pooled balance equals the movements that touched that location, and every
movement is signed in the audit trail. Each check here reads and returns a
finding; none of them repairs anything.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Any

from tarekeep.domain.settlement_queries import CASH_BALANCES
from tarekeep.spec.enums import ContainerState, MovementKind, PartyRole, Tracking

HELD_STATES = (
    ContainerState.ISSUED.value,
    ContainerState.IN_TRANSIT.value,
    ContainerState.LOST.value,
)
FREE_STATES = (
    ContainerState.AVAILABLE.value,
    ContainerState.QUARANTINE.value,
    ContainerState.SCRAPPED.value,
)


@dataclass(frozen=True)
class Check:
    """One invariant, and what the ledger says about it."""

    name: str
    description: str
    passed: bool
    checked: int
    failures: tuple[str, ...]

    def payload(self) -> dict[str, object]:
        return {
            "name": self.name,
            "description": self.description,
            "passed": self.passed,
            "checked": self.checked,
            "failures": list(self.failures),
        }


def movements_match_holdings(connection: sqlite3.Connection) -> Check:
    """Every issue opened what it issued, and every outflow consumed what it took."""
    rows = connection.execute(
        """
        WITH issued AS (
            SELECT issue_movement_id AS movement_id, SUM(quantity_issued) AS quantity
            FROM deposit_holdings GROUP BY issue_movement_id
        ), consumed AS (
            SELECT movement_id, SUM(quantity) AS quantity
            FROM holding_consumptions GROUP BY movement_id
        )
        SELECT m.id, m.kind, m.quantity, m.from_party_id, m.to_party_id,
               COALESCE(issued.quantity, 0) AS issued_quantity,
               COALESCE(consumed.quantity, 0) AS consumed_quantity
        FROM movements AS m
        LEFT JOIN issued ON issued.movement_id = m.id
        LEFT JOIN consumed ON consumed.movement_id = m.id
        """
    ).fetchall()
    failures: list[str] = []
    for row in rows:
        kind = MovementKind(str(row["kind"]))
        inflow = row["to_party_id"] is not None and kind in {
            MovementKind.ISSUE,
            MovementKind.TRANSFER,
        }
        if inflow and int(row["issued_quantity"]) != int(row["quantity"]):
            failures.append(
                f"{row['id']}: {kind.value} of {row['quantity']} opened "
                f"{row['issued_quantity']} in holdings"
            )
        outflow = row["from_party_id"] is not None and kind in {
            MovementKind.RETURN,
            MovementKind.TRANSFER,
            MovementKind.DAMAGE,
            MovementKind.LOSS,
        }
        if outflow and int(row["consumed_quantity"]) != int(row["quantity"]):
            failures.append(
                f"{row['id']}: {kind.value} of {row['quantity']} consumed "
                f"{row['consumed_quantity']} from holdings"
            )
    return Check(
        name="movements_match_holdings",
        description="every movement touched the deposit holdings it claims",
        passed=not failures,
        checked=len(rows),
        failures=tuple(failures),
    )


def holdings_match_consumptions(connection: sqlite3.Connection) -> Check:
    """Every open lot is what it was issued as, less what its movements took."""
    rows = connection.execute(
        """
        SELECT h.id, h.quantity_issued, h.quantity_outstanding,
               COALESCE((
                   SELECT SUM(hc.quantity) FROM holding_consumptions AS hc
                   WHERE hc.holding_id = h.id
               ), 0) AS consumed
        FROM deposit_holdings AS h
        ORDER BY h.id
        """
    ).fetchall()
    failures: list[str] = []
    for row in rows:
        expected = int(row["quantity_issued"]) - int(row["consumed"])
        if expected != int(row["quantity_outstanding"]):
            failures.append(
                f"{row['id']}: issued {row['quantity_issued']} and consumed "
                f"{row['consumed']}, so {expected} should be outstanding, "
                f"not {row['quantity_outstanding']}"
            )
    return Check(
        name="holdings_match_consumptions",
        description="every lot is its issue less what the movements took from it",
        passed=not failures,
        checked=len(rows),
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


def settlements_do_not_overdraw(connection: sqlite3.Connection) -> Check:
    """No party has been handed back more deposit cash than it paid in."""
    rows = connection.execute(
        f"""
        SELECT p.code AS party_code, s.held, s.refunded
        FROM parties AS p
        JOIN ({CASH_BALANCES}) AS s ON s.party_id = p.id
        ORDER BY p.code
        """,
        {"on": None},
    ).fetchall()
    failures = [
        f"{row['party_code']}: {row['held']} cent(s) held, so a refund went past what was paid in"
        for row in rows
        if int(row["held"]) < 0 and int(row["refunded"]) > 0
    ]
    return Check(
        name="settlements_do_not_overdraw",
        description="no party was handed back more deposit than it paid in",
        passed=not failures,
        checked=len(rows),
        failures=tuple(failures),
    )


def settlement_reversals_match_their_originals(connection: sqlite3.Connection) -> Check:
    """A correction mirrors the receipt it corrects, in the opposite direction.

    The tool writes a reversal from the original it read, so a row that disagrees with
    it was written around the tool. The question is worth asking because a reversal
    with the wrong amount or the wrong party still nets to something, and that
    something is a cash position nobody can explain.
    """
    rows = connection.execute(
        """
        SELECT r.id AS reversal_id, r.kind AS kind, r.amount_cents AS amount,
               r.party_id AS party_id, o.kind AS original_kind,
               o.amount_cents AS original_amount, o.party_id AS original_party,
               o.reverses_settlement_id AS nested,
               r.occurred_on AS reversal_on, o.occurred_on AS original_on
        FROM settlements AS r
        JOIN settlements AS o ON o.id = r.reverses_settlement_id
        ORDER BY r.id
        """
    ).fetchall()
    failures: list[str] = []
    for row in rows:
        if int(row["amount"]) != int(row["original_amount"]):
            failures.append(
                f"{row['reversal_id']} corrects {row['original_amount']} cent(s) "
                f"with {row['amount']}"
            )
        if str(row["party_id"]) != str(row["original_party"]):
            failures.append(f"{row['reversal_id']} corrects another party's receipt")
        if str(row["kind"]) == str(row["original_kind"]):
            failures.append(
                f"{row['reversal_id']} corrects a {row['kind']} with the same direction"
            )
        if row["nested"] is not None:
            failures.append(f"{row['reversal_id']} corrects a correction")
        if str(row["reversal_on"]) < str(row["original_on"]):
            failures.append(
                f"{row['reversal_id']} is dated {row['reversal_on']}, "
                f"before the receipt it corrects ({row['original_on']})"
            )
    return Check(
        name="settlement_reversals_match_their_originals",
        description="every settlement correction mirrors the receipt it names",
        passed=not failures,
        checked=len(rows),
        failures=tuple(failures),
    )


def containers_match_holders(connection: sqlite3.Connection) -> Check:
    """A container is held by someone exactly when its state says it is out."""
    rows = connection.execute(
        "SELECT id, serial, state, holder_party_id FROM containers"
    ).fetchall()
    failures: list[str] = []
    for row in rows:
        state = str(row["state"])
        holder = row["holder_party_id"]
        if state in HELD_STATES and holder is None:
            failures.append(f"{row['serial']}: {state} with no holder")
        if state in FREE_STATES and holder is not None:
            failures.append(f"{row['serial']}: {state} but still held")
    return Check(
        name="containers_match_holders",
        description="a container has a holder exactly when it is out of the yard",
        passed=not failures,
        checked=len(rows),
        failures=tuple(failures),
    )


def pool_balances_match_movements(connection: sqlite3.Connection) -> Check:
    """Each location's pooled balance equals the net effect of its movements."""
    expected = connection.execute(
        """
        WITH pooled AS (
            SELECT id FROM container_types WHERE tracking = 'pooled'
        ), deltas AS (
            SELECT type_id, party_id, SUM(delta) AS delta FROM (
                SELECT type_id, NULL AS party_id, quantity AS delta
                FROM movements WHERE kind = 'intake'
                UNION ALL
                SELECT type_id, NULL AS party_id, -quantity
                FROM movements WHERE kind = 'issue'
                  AND NOT EXISTS (SELECT 1 FROM movements AS lost
                                  WHERE lost.id = movements.reverses_movement_id
                                  AND lost.kind = 'loss')
                UNION ALL
                SELECT type_id, to_party_id AS party_id, quantity
                FROM movements WHERE kind = 'issue'
                UNION ALL
                SELECT type_id, NULL AS party_id, quantity FROM movements WHERE kind = 'return'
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
                FROM movements WHERE kind IN ('loss', 'damage')
                UNION ALL
                SELECT type_id, NULL AS party_id, quantity
                FROM movements WHERE kind = 'release'
                UNION ALL
                SELECT type_id, NULL AS party_id, -quantity
                FROM movements WHERE kind = 'scrap'
                UNION ALL
                SELECT type_id, NULL AS party_id, adjust_delta FROM movements WHERE kind = 'adjust'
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
    for row in expected:
        if int(row["quantity"]) != int(row["delta"]):
            location = row["party_id"] or "site"
            failures.append(
                f"{row['type_id']} at {location}: balance {row['quantity']}, "
                f"movements say {row['delta']}"
            )
    return Check(
        name="pool_balances_match_movements",
        description="every pooled balance equals the movements that produced it",
        passed=not failures,
        checked=len(expected),
        failures=tuple(failures),
    )


def movements_are_signed(connection: sqlite3.Connection) -> Check:
    """Every movement has an audit event naming an actor."""
    rows = connection.execute(
        """
        SELECT m.id FROM movements AS m
        WHERE NOT EXISTS (
            SELECT 1 FROM audit_events AS a
            WHERE a.entity_type = 'movement' AND a.entity_id = m.id
              AND length(trim(a.actor_id)) > 0
        )
        """
    ).fetchall()
    failures = tuple(f"{row['id']}: no signed audit event" for row in rows)
    total: Any = connection.execute("SELECT count(*) FROM movements").fetchone()[0]
    return Check(
        name="movements_are_signed",
        description="every movement carries a signature in the audit trail",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def counts_match_their_postings(connection: sqlite3.Connection) -> Check:
    """Every posted count booked a movement for each difference it found.

    Posting writes the movements and then stamps the session, so a session that
    says it was posted and has nothing in the ledger behind one of its lines is a
    variance the operator believes is booked and is not. The reverse is a movement
    charged to a count that never finished, which no report will ever look at
    again.
    """
    unbooked = connection.execute(
        """
        SELECT cs.id AS session_id, cl.type_id, cl.variance_quantity
        FROM count_sessions AS cs
        JOIN count_lines AS cl ON cl.session_id = cs.id
        WHERE cs.status = 'posted'
          AND cl.variance_quantity IS NOT NULL
          AND cl.variance_quantity != 0
          AND NOT EXISTS (
              SELECT 1 FROM movements AS m
              WHERE m.reference = 'count ' || cs.id
                AND m.type_id = cl.type_id
                AND m.quantity = ABS(cl.variance_quantity)
          )
        ORDER BY cs.id, cl.position
        """
    ).fetchall()
    stray = connection.execute(
        """
        SELECT m.id, m.reference FROM movements AS m
        WHERE m.reference LIKE 'count %'
          AND NOT EXISTS (
              SELECT 1 FROM count_sessions AS cs
              WHERE 'count ' || cs.id = m.reference AND cs.status = 'posted'
          )
        ORDER BY m.id
        """
    ).fetchall()
    failures = tuple(
        f"{row['session_id']}: {row['type_id']} variance {row['variance_quantity']} "
        "has no movement behind it"
        for row in unbooked
    ) + tuple(
        f"{row['id']}: booked to {row['reference']}, which is not a posted count" for row in stray
    )
    total = connection.execute(
        "SELECT count(*) FROM count_sessions WHERE status = 'posted'"
    ).fetchone()[0]
    return Check(
        name="counts_match_their_postings",
        description="every posted count has the movements its variances asked for",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def containers_hold_the_right_role(connection: sqlite3.Connection) -> Check:
    """Who holds a container matches the state it is in.

    A container out with a customer is out with a customer, and one on the road is with
    a carrier: the tool decides that at the transfer, so a row that says otherwise was
    written around it. A loss keeps whoever was holding it when it went missing, which
    is the only reason the third state is on this list.
    """
    wanted = {
        ContainerState.ISSUED.value: (PartyRole.CUSTOMER,),
        ContainerState.IN_TRANSIT.value: (PartyRole.CARRIER,),
        ContainerState.LOST.value: (PartyRole.CUSTOMER, PartyRole.CARRIER),
    }
    rows = connection.execute(
        """
        SELECT c.id, c.serial, c.state, p.code AS holder_code, p.role AS holder_role
        FROM containers AS c
        JOIN parties AS p ON p.id = c.holder_party_id
        WHERE c.state IN ('issued', 'in_transit', 'lost')
        ORDER BY c.serial
        """
    ).fetchall()
    failures = tuple(
        f"{row['serial']}: {row['state']} with {row['holder_code']} ({row['holder_role']})"
        for row in rows
        if PartyRole(str(row["holder_role"])) not in wanted[str(row["state"])]
    )
    total = connection.execute("SELECT count(*) FROM containers").fetchone()[0]
    return Check(
        name="containers_hold_the_right_role",
        description="a customer holds what is out, a carrier holds what is on the road",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def holdings_belong_to_customers(connection: sqlite3.Connection) -> Check:
    """Every deposit lot is a customer's, or a carrier's while the stock is on the road.

    A transfer carries the deposit with the stock, so a carrier answers for what it picked
    up. The tool refuses to issue to a carrier or a depot: any other lot against one of them
    is a deposit charged to a party that never took the stock.
    """
    rows = connection.execute(
        """
        SELECT h.id AS holding_id, p.code AS party_code, p.role AS party_role
        FROM deposit_holdings AS h
        JOIN parties AS p ON p.id = h.party_id
        JOIN movements AS m ON m.id = h.issue_movement_id
        WHERE p.role != :customer AND NOT (p.role = :carrier AND m.kind = :transfer)
        ORDER BY h.id
        """,
        {
            "customer": PartyRole.CUSTOMER.value,
            "carrier": PartyRole.CARRIER.value,
            "transfer": MovementKind.TRANSFER.value,
        },
    ).fetchall()
    failures = tuple(
        f"{row['holding_id']}: held by {row['party_code']} ({row['party_role']})" for row in rows
    )
    total = connection.execute("SELECT count(*) FROM deposit_holdings").fetchone()[0]
    return Check(
        name="holdings_belong_to_customers",
        description="every deposit lot is held against a customer",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def holdings_charge_their_own_lot(connection: sqlite3.Connection) -> Check:
    """Every lot names the issue that opened it, for the same party and type.

    A lot is the deposit side of one issue movement: the party that took the stock and the
    type it took. When the two disagree, the deposit sits against a customer who never had
    the containers, and every statement built from the lot charges the wrong account.
    """
    rows = connection.execute(
        """
        SELECT h.id AS holding_id, h.party_id AS held_by, m.to_party_id AS issued_to,
               t.code AS lot_type, mt.code AS movement_type
        FROM deposit_holdings AS h
        JOIN movements AS m ON m.id = h.issue_movement_id
        JOIN container_types AS t ON t.id = h.type_id
        JOIN container_types AS mt ON mt.id = m.type_id
        WHERE m.to_party_id IS NOT h.party_id OR m.type_id IS NOT h.type_id
        ORDER BY h.id
        """
    ).fetchall()
    failures = tuple(
        f"{row['holding_id']}: lot of {row['lot_type']} for {row['held_by']} "
        f"opened by an issue of {row['movement_type']} to {row['issued_to']}"
        for row in rows
    )
    total = connection.execute("SELECT count(*) FROM deposit_holdings").fetchone()[0]
    return Check(
        name="holdings_charge_their_own_lot",
        description="every lot was opened by an issue of its own type to its own party",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def consumptions_take_their_lots_type(connection: sqlite3.Connection) -> Check:
    """Every consumption is drawn from a lot of the type the movement carried.

    A return of crates that closes trays leaves the trays on the book and the crates gone,
    so the liability follows the wrong stock and the next count cannot reconcile.
    """
    rows = connection.execute(
        """
        SELECT hc.holding_id, hc.movement_id, t.code AS lot_type, mt.code AS movement_type
        FROM holding_consumptions AS hc
        JOIN deposit_holdings AS h ON h.id = hc.holding_id
        JOIN movements AS m ON m.id = hc.movement_id
        JOIN container_types AS t ON t.id = h.type_id
        JOIN container_types AS mt ON mt.id = m.type_id
        WHERE m.type_id IS NOT h.type_id
        ORDER BY hc.holding_id, hc.movement_id
        """
    ).fetchall()
    failures = tuple(
        f"{row['movement_id']} of {row['movement_type']} took from lot {row['holding_id']} "
        f"of {row['lot_type']}"
        for row in rows
    )
    total = connection.execute("SELECT count(*) FROM holding_consumptions").fetchone()[0]
    return Check(
        name="consumptions_take_their_lots_type",
        description="every consumption draws on a lot of the type the movement carried",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def corrections_undo_the_other_kind(connection: sqlite3.Connection) -> Check:
    """A correction takes back a settlement of the opposite kind.

    Money collected is undone by a refunded row and money refunded by a collected one; a
    correction that repeats the kind it corrects moves the cash the wrong way twice, and the
    balance it leaves is a number nobody can explain from the paper.
    """
    rows = connection.execute(
        """
        SELECT c.id AS correction_id, c.kind AS correction_kind, o.kind AS original_kind
        FROM settlements AS c
        JOIN settlements AS o ON o.id = c.reverses_settlement_id
        WHERE c.kind = o.kind
        ORDER BY c.id
        """
    ).fetchall()
    failures = tuple(
        f"{row['correction_id']}: a {row['correction_kind']} correction of a "
        f"{row['original_kind']} settlement"
        for row in rows
    )
    total = connection.execute(
        "SELECT count(*) FROM settlements WHERE reverses_settlement_id IS NOT NULL"
    ).fetchone()[0]
    return Check(
        name="corrections_undo_the_other_kind",
        description="every correction reverses a settlement of the opposite kind",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def count_lines_are_not_negative(connection: sqlite3.Connection) -> Check:
    """A counted quantity is a count of containers, so it cannot be below zero.

    A negative line posts a variance that puts stock back into the pool out of nothing, and
    the balance it creates cannot be matched by any movement.
    """
    rows = connection.execute(
        """
        SELECT session_id, position, counted_quantity
        FROM count_lines
        WHERE counted_quantity < 0
        ORDER BY session_id, position
        """
    ).fetchall()
    failures = tuple(
        f"{row['session_id']}/{row['position']}: counted {row['counted_quantity']}" for row in rows
    )
    total = connection.execute("SELECT count(*) FROM count_lines").fetchone()[0]
    return Check(
        name="count_lines_are_not_negative",
        description="every counted quantity is zero or more",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def containers_follow_their_type_tracking(connection: sqlite3.Connection) -> Check:
    """A registered container belongs to a type that is tracked by serial.

    A pooled type is counted in a pool and never carries a serial; a container row against
    one is stock counted twice, once in the pool and once as a serial, and the two counts
    can never be made to agree.
    """
    rows = connection.execute(
        """
        SELECT c.serial AS serial, t.code AS type_code, t.tracking AS tracking
        FROM containers AS c
        JOIN container_types AS t ON t.id = c.type_id
        WHERE t.tracking != :serial
        ORDER BY c.serial
        """,
        {"serial": Tracking.SERIAL.value},
    ).fetchall()
    failures = tuple(
        f"{row['serial']}: registered under {row['type_code']} ({row['tracking']})" for row in rows
    )
    total = connection.execute("SELECT count(*) FROM containers").fetchone()[0]
    return Check(
        name="containers_follow_their_type_tracking",
        description="every registered container belongs to a serial-tracked type",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def settlements_belong_to_customers(connection: sqlite3.Connection) -> Check:
    """Deposit money is held for a customer, never for a carrier or the depot itself.

    A settlement against a carrier is cash the depot took from a party that never paid a
    deposit, and the reconciliation it feeds compares it with stock the carrier never held.
    """
    rows = connection.execute(
        """
        SELECT s.id AS settlement_id, p.code AS party_code, p.role AS party_role
        FROM settlements AS s
        JOIN parties AS p ON p.id = s.party_id
        WHERE p.role != :customer
        ORDER BY s.id
        """,
        {"customer": PartyRole.CUSTOMER.value},
    ).fetchall()
    failures = tuple(
        f"{row['settlement_id']}: against {row['party_code']} ({row['party_role']})" for row in rows
    )
    total = connection.execute("SELECT count(*) FROM settlements").fetchone()[0]
    return Check(
        name="settlements_belong_to_customers",
        description="every deposit settlement is against a customer",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def holdings_charge_a_rate(connection: sqlite3.Connection) -> Check:
    """Every deposit lot carries a rate above zero.

    A lot charged at nothing carries no deposit, so the stock sits with the customer free
    while the statement says nothing is owed, and the depot has no claim on it.
    """
    rows = connection.execute(
        """
        SELECT h.id AS holding_id, h.rate_cents AS rate_cents
        FROM deposit_holdings AS h
        WHERE h.rate_cents <= 0
        ORDER BY h.id
        """
    ).fetchall()
    failures = tuple(f"{row['holding_id']}: charged at {row['rate_cents']}" for row in rows)
    total = connection.execute("SELECT count(*) FROM deposit_holdings").fetchone()[0]
    return Check(
        name="holdings_charge_a_rate",
        description="every deposit lot carries a rate above zero",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def deposit_rates_are_positive(connection: sqlite3.Connection) -> Check:
    """Every deposit price on file is above zero.

    A rate row at nothing prices a whole stretch of issues at free: the lot opens at zero and
    the customer owes no deposit for stock they hold. The tool refuses such a price, so a row
    like it was written around the tool.
    """
    rows = connection.execute(
        """
        SELECT r.id AS rate_id, t.code AS type_code, r.deposit_cents AS cents
        FROM deposit_rates AS r
        JOIN container_types AS t ON t.id = r.container_type_id
        WHERE r.deposit_cents <= 0
        ORDER BY r.id
        """
    ).fetchall()
    failures = tuple(
        f"{row['type_code']}: a rate of {row['cents']} from {row['rate_id']}" for row in rows
    )
    total = connection.execute("SELECT count(*) FROM deposit_rates").fetchone()[0]
    return Check(
        name="deposit_rates_are_positive",
        description="every deposit price on file is above zero",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def posted_counts_say_they_are_posted(connection: sqlite3.Connection) -> Check:
    """A count with a posting time is a posted count, and one without is not.

    The posting time is what every coverage and turnover report reads. A session marked open
    that carries a posting time is counted as covered by some reports and as outstanding by
    others, and the two cannot both be right.
    """
    rows = connection.execute(
        """
        SELECT id AS session_id, status, posted_at
        FROM count_sessions
        WHERE (posted_at IS NOT NULL AND status != :posted)
           OR (posted_at IS NULL AND status = :posted)
        ORDER BY id
        """,
        {"posted": "posted"},
    ).fetchall()
    failures = tuple(
        f"{row['session_id']}: {row['status']} with posted_at {row['posted_at']}" for row in rows
    )
    total = connection.execute("SELECT count(*) FROM count_sessions").fetchone()[0]
    return Check(
        name="posted_counts_say_they_are_posted",
        description="a count carries a posting time exactly when it is posted",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def promises_belong_to_customers(connection: sqlite3.Connection) -> Check:
    """A promise is stock set aside for a customer.

    A carrier moves stock and the depot stores it; neither collects a deposit, so a promise
    against one holds stock out of the pool for a party that will never take it.
    """
    rows = connection.execute(
        """
        SELECT r.id AS promise_id, p.code AS party_code, p.role AS party_role
        FROM reservations AS r
        JOIN parties AS p ON p.id = r.party_id
        WHERE p.role != :customer
        ORDER BY r.id
        """,
        {"customer": PartyRole.CUSTOMER.value},
    ).fetchall()
    failures = tuple(
        f"{row['promise_id']}: promised to {row['party_code']} ({row['party_role']})"
        for row in rows
    )
    total = connection.execute("SELECT count(*) FROM reservations").fetchone()[0]
    return Check(
        name="promises_belong_to_customers",
        description="every promise is made to a customer",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def statements_belong_to_customers(connection: sqlite3.Connection) -> Check:
    """A statement is an account page for a customer.

    A statement issued to a carrier asks for deposit on stock that party never held, and the
    money it claims is not owed by anyone.
    """
    rows = connection.execute(
        """
        SELECT s.id AS statement_id, p.code AS party_code, p.role AS party_role
        FROM statements AS s
        JOIN parties AS p ON p.id = s.party_id
        WHERE p.role != :customer
        ORDER BY s.id
        """,
        {"customer": PartyRole.CUSTOMER.value},
    ).fetchall()
    failures = tuple(
        f"{row['statement_id']}: issued to {row['party_code']} ({row['party_role']})"
        for row in rows
    )
    total = connection.execute("SELECT count(*) FROM statements").fetchone()[0]
    return Check(
        name="statements_belong_to_customers",
        description="every statement is issued to a customer",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def closed_lots_are_empty(connection: sqlite3.Connection) -> Check:
    """A lot is closed only when nothing is left in it.

    A lot marked closed with stock still out is a deposit the statements stop charging while
    the containers are still with the customer, so the depot holds no claim on them.
    """
    rows = connection.execute(
        """
        SELECT h.id AS holding_id, h.closed_on, h.quantity_outstanding
        FROM deposit_holdings AS h
        WHERE h.closed_on IS NOT NULL AND h.quantity_outstanding > 0
        ORDER BY h.id
        """
    ).fetchall()
    failures = tuple(
        f"{row['holding_id']}: closed on {row['closed_on']} with "
        f"{row['quantity_outstanding']} still out"
        for row in rows
    )
    total = connection.execute(
        "SELECT count(*) FROM deposit_holdings WHERE closed_on IS NOT NULL"
    ).fetchone()[0]
    return Check(
        name="closed_lots_are_empty",
        description="every closed lot has nothing outstanding",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def retired_containers_are_in_the_depot(connection: sqlite3.Connection) -> Check:
    """A container carries a retirement date exactly when it has been scrapped.

    The retirement date is what the pool reports leave out. A container marked retired while
    it still stands available or out with a customer is dropped from the pool with the stock
    still there, and the count that follows cannot find it anywhere.
    """
    rows = connection.execute(
        """
        SELECT c.serial AS serial, c.retired_on, c.state
        FROM containers AS c
        WHERE (c.retired_on IS NOT NULL AND c.state != :scrapped)
           OR (c.retired_on IS NULL AND c.state = :scrapped)
        ORDER BY c.serial
        """,
        {"scrapped": ContainerState.SCRAPPED.value},
    ).fetchall()
    failures = tuple(
        f"{row['serial']}: retired on {row['retired_on']} while {row['state']}" for row in rows
    )
    total = connection.execute(
        "SELECT count(*) FROM containers WHERE retired_on IS NOT NULL OR state = :scrapped",
        {"scrapped": ContainerState.SCRAPPED.value},
    ).fetchone()[0]
    return Check(
        name="retired_containers_are_in_the_depot",
        description="every retired container is out of circulation",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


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


def posted_counts_counted_something(connection: sqlite3.Connection) -> Check:
    """A count that was posted counted at least one line.

    A posted session with no lines posts no variance and covers no type, but every coverage
    report reads it as the type having been counted, so the gap it hides never gets looked at.
    """
    rows = connection.execute(
        """
        SELECT s.id AS session_id
        FROM count_sessions AS s
        WHERE s.status = :posted
          AND NOT EXISTS (SELECT 1 FROM count_lines AS l WHERE l.session_id = s.id)
        ORDER BY s.id
        """,
        {"posted": "posted"},
    ).fetchall()
    failures = tuple(f"{row['session_id']}: posted with no lines" for row in rows)
    total = connection.execute(
        "SELECT count(*) FROM count_sessions WHERE status = :posted", {"posted": "posted"}
    ).fetchone()[0]
    return Check(
        name="posted_counts_counted_something",
        description="every posted count has at least one line",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def movements_name_the_right_sides(connection: sqlite3.Connection) -> Check:
    """Each movement names the parties its kind moves stock between.

    Stock comes in from nowhere and leaves to a customer; it goes back from a customer and
    leaves the book; a transfer leaves one party for another. A movement that names the wrong
    sides puts stock in a party's hands that never received it, and the balance it leaves
    cannot be explained by the paper.
    """
    rows = connection.execute(
        """
        SELECT m.id AS movement_id, m.kind AS kind,
               m.from_party_id AS from_party, m.to_party_id AS to_party
        FROM movements AS m
        ORDER BY m.id
        """
    ).fetchall()
    failures: list[str] = []
    for row in rows:
        kind = MovementKind(str(row["kind"]))
        has_from = row["from_party"] is not None
        has_to = row["to_party"] is not None
        expected = {
            MovementKind.INTAKE: (False, False),
            MovementKind.ISSUE: (False, True),
            MovementKind.RETURN: (True, False),
            MovementKind.LOSS: (True, False),
            MovementKind.DAMAGE: (True, False),
            MovementKind.RELEASE: (False, False),
            MovementKind.SCRAP: (False, False),
            MovementKind.TRANSFER: (True, True),
        }.get(kind)
        if expected is None or (has_from, has_to) == expected:
            continue
        failures.append(
            f"{row['movement_id']}: {kind.value} names from={row['from_party']} "
            f"to={row['to_party']}"
        )
    return Check(
        name="movements_name_the_right_sides",
        description="every movement names the parties its kind moves stock between",
        passed=not failures,
        checked=len(rows),
        failures=tuple(failures),
    )


def closed_lots_close_after_they_open(connection: sqlite3.Connection) -> Check:
    """A lot is closed on or after the day it was issued.

    A closing date before the issue date reads as a lot that was emptied before it existed,
    and every ageing report built on it puts the stock in the wrong bucket.
    """
    rows = connection.execute(
        """
        SELECT h.id AS holding_id, h.issued_on, h.closed_on
        FROM deposit_holdings AS h
        WHERE h.closed_on IS NOT NULL AND h.closed_on < h.issued_on
        ORDER BY h.id
        """
    ).fetchall()
    failures = tuple(
        f"{row['holding_id']}: closed on {row['closed_on']} but issued {row['issued_on']}"
        for row in rows
    )
    total = connection.execute(
        "SELECT count(*) FROM deposit_holdings WHERE closed_on IS NOT NULL"
    ).fetchone()[0]
    return Check(
        name="closed_lots_close_after_they_open",
        description="every closed lot closes on or after the day it opened",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def settlements_are_recorded_after_they_moved(connection: sqlite3.Connection) -> Check:
    """A settlement is written down on or after the day the money moved.

    A row recorded before the day it says the money moved was written before the event it
    records, which no clerk can have done, and the audit trail it feeds is out of order.
    """
    rows = connection.execute(
        """
        SELECT s.id AS settlement_id, s.occurred_on, s.recorded_at
        FROM settlements AS s
        WHERE substr(s.recorded_at, 1, 10) < s.occurred_on
        ORDER BY s.id
        """
    ).fetchall()
    failures = tuple(
        f"{row['settlement_id']}: recorded {row['recorded_at']} for {row['occurred_on']}"
        for row in rows
    )
    total = connection.execute("SELECT count(*) FROM settlements").fetchone()[0]
    return Check(
        name="settlements_are_recorded_after_they_moved",
        description="every settlement is recorded on or after the day it moved",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def statement_lines_fall_inside_their_period(connection: sqlite3.Connection) -> Check:
    """Every line a statement carries happened inside the days it covers.

    A line dated outside the period is money charged in a month the statement does not cover,
    so the customer is billed twice for it or never, and the closing figure the statement
    prints cannot be rebuilt from the movements it names.
    """
    rows = connection.execute(
        """
        SELECT l.statement_id AS statement_id, l.position AS position, l.occurred_on,
               s.period_start AS period_start, s.period_end AS period_end
        FROM statement_lines AS l
        JOIN statements AS s ON s.id = l.statement_id
        WHERE l.occurred_on < s.period_start OR l.occurred_on > s.period_end
        ORDER BY l.statement_id, l.position
        """
    ).fetchall()
    failures = tuple(
        f"{row['statement_id']}/{row['position']}: {row['occurred_on']} outside "
        f"{row['period_start']}..{row['period_end']}"
        for row in rows
    )
    total = connection.execute("SELECT count(*) FROM statement_lines").fetchone()[0]
    return Check(
        name="statement_lines_fall_inside_their_period",
        description="every statement line falls inside the days the statement covers",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def audit_trail_runs_forwards(connection: sqlite3.Connection) -> Check:
    """The audit trail is written in the order things happened.

    A row stamped earlier than the row before it was written into the past, and the trail it
    belongs to can no longer say what the ledger looked like at any moment: the answer would
    depend on which row is read first.
    """
    rows = connection.execute(
        """
        SELECT a.position AS position, a.at AS at, p.at AS previous_at
        FROM audit_events AS a
        JOIN audit_events AS p ON p.position = (
            SELECT MAX(b.position) FROM audit_events AS b WHERE b.position < a.position
        )
        WHERE a.at < p.at
        ORDER BY a.position
        """
    ).fetchall()
    failures = tuple(
        f"{row['position']}: stamped {row['at']} after {row['previous_at']}" for row in rows
    )
    total = connection.execute("SELECT count(*) FROM audit_events").fetchone()[0]
    return Check(
        name="audit_trail_runs_forwards",
        description="every audit row is stamped at or after the row before it",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def consumptions_come_after_their_lots(connection: sqlite3.Connection) -> Check:
    """Nothing leaves a lot before the lot was opened.

    A movement dated before the issue it draws on takes stock out of a lot that did not exist
    yet, so the outstanding the reports read is negative at that point and the age of the lot
    is wrong from its first day.
    """
    rows = connection.execute(
        """
        SELECT hc.holding_id AS holding_id, hc.movement_id AS movement_id,
               h.issued_on AS issued_on, m.occurred_on AS occurred_on
        FROM holding_consumptions AS hc
        JOIN deposit_holdings AS h ON h.id = hc.holding_id
        JOIN movements AS m ON m.id = hc.movement_id
        WHERE m.occurred_on < h.issued_on
        ORDER BY hc.holding_id, hc.movement_id
        """
    ).fetchall()
    failures = tuple(
        f"{row['movement_id']}: {row['occurred_on']} takes from lot {row['holding_id']} "
        f"opened {row['issued_on']}"
        for row in rows
    )
    total = connection.execute("SELECT count(*) FROM holding_consumptions").fetchone()[0]
    return Check(
        name="consumptions_come_after_their_lots",
        description="every consumption happens on or after its lot was opened",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )
