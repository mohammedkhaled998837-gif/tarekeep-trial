"""The record-side invariants: the audit trail, the statements, the closed months.

The stock-side checks live in :mod:`tarekeep.domain.audit_invariants`; these answer a
different question - was the record kept honestly - and are read by the same report.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date

from tarekeep.domain import statement_audit
from tarekeep.domain.audit_invariants import Check
from tarekeep.domain.holding_queries import liability_as_of
from tarekeep.domain.parties import list_parties
from tarekeep.domain.settlement_queries import cash_held, cash_held_as_of
from tarekeep.money import format_cents


def movements_are_on_the_record(connection: sqlite3.Connection) -> Check:
    """Every movement has the signed audit event that recorded it.

    The event is written in the same transaction as the movement, so a movement
    without one was written around the tool: the ledger would still add up while
    the record of who did it had a hole in it.
    """
    rows = connection.execute(
        """
        SELECT m.id AS id, m.kind AS kind
        FROM movements AS m
        LEFT JOIN audit_events AS e
          ON e.entity_type = 'movement'
         AND e.entity_id = m.id
         AND e.action = 'movement.' || m.kind
        WHERE e.position IS NULL
        ORDER BY m.id
        """
    ).fetchall()
    return Check(
        name="movements_are_on_the_record",
        description="every movement has the audit event that recorded it",
        passed=not rows,
        checked=int(connection.execute("SELECT count(*) FROM movements").fetchone()[0]),
        failures=tuple(
            f"movement {row['id']} ({row['kind']}) has no signed audit event" for row in rows
        ),
    )


def settlements_are_on_the_record(connection: sqlite3.Connection) -> Check:
    """Every settlement has the signed audit event that recorded it.

    The event is written in the same transaction as the money, so a settlement without
    one was written around the tool. That matters more here than anywhere else: cash
    is the number an operator is asked to explain, and the record of who moved it is
    the only answer. Money of a merged customer is on the record of the account it was
    booked on at the time.
    """
    rows = connection.execute(
        """
        WITH RECURSIVE records(party_id, was) AS (
            SELECT entity_id, json_extract(before_json, '$.source.id')
            FROM audit_events WHERE action = 'party.merge'
            UNION
            SELECT r.party_id, json_extract(m.before_json, '$.source.id')
            FROM records AS r
            JOIN audit_events AS m ON m.action = 'party.merge' AND m.entity_id = r.was
        )
        SELECT s.id AS id, s.kind AS kind, s.reverses_settlement_id AS reverses
        FROM settlements AS s
        LEFT JOIN audit_events AS e
          ON e.entity_type = 'party'
         AND (e.entity_id = s.party_id
              OR e.entity_id IN (SELECT was FROM records WHERE party_id = s.party_id))
         AND e.action = CASE
             WHEN s.reverses_settlement_id IS NULL THEN 'settlement.' || s.kind
             ELSE 'settlement.reversed'
         END
         AND e.after_json LIKE '%' || s.id || '%'
        WHERE e.position IS NULL
        ORDER BY s.id
        """
    ).fetchall()
    return Check(
        name="settlements_are_on_the_record",
        description="every settlement has the audit event that recorded it",
        passed=not rows,
        checked=int(connection.execute("SELECT count(*) FROM settlements").fetchone()[0]),
        failures=tuple(
            f"settlement {row['id']} ({row['kind']}) has no signed audit event" for row in rows
        ),
    )


def statements_add_up(connection: sqlite3.Connection) -> Check:
    """Every statement's totals equal the lines it stores."""
    checked, failures = statement_audit.statements_add_up(connection)
    return Check(
        name="statements_add_up",
        description="every statement's totals equal the lines it stores",
        passed=not failures,
        checked=checked,
        failures=failures,
    )


def closed_periods_hold_no_movements(connection: sqlite3.Connection) -> Check:
    """An entry must be on the signed record before the close, even within one second."""
    rows = connection.execute(
        """
        SELECT m.id, m.occurred_on, c.id AS period_id
        FROM movements AS m
        JOIN closed_periods AS c
          ON c.reopened_at IS NULL
         AND m.occurred_on BETWEEN c.period_start AND c.period_end
        WHERE m.recorded_at > c.closed_at OR NOT EXISTS (
            SELECT 1 FROM audit_events AS entry
            JOIN audit_events AS closing ON closing.entity_id = c.id
              AND closing.action = 'period.close' AND entry.position < closing.position
            WHERE entry.entity_type = 'movement' AND entry.entity_id = m.id
              AND json_extract(entry.after_json, '$.occurred_on') = m.occurred_on
        )
        ORDER BY m.occurred_on, m.id
        """
    ).fetchall()
    return Check(
        name="closed_periods_hold_no_movements",
        description="every movement in a closed period was recorded before the close",
        passed=not rows,
        checked=int(connection.execute("SELECT count(*) FROM closed_periods").fetchone()[0]),
        failures=tuple(
            f"movement {row['id']} on {row['occurred_on']} is inside {row['period_id']}"
            for row in rows
        ),
    )


def closed_periods_hold_no_settlements(connection: sqlite3.Connection) -> Check:
    """A payment in a closed period must have been recorded before the close."""
    rows = connection.execute(
        """
        SELECT s.id, s.occurred_on, c.id AS period_id
        FROM settlements AS s
        JOIN closed_periods AS c
          ON c.reopened_at IS NULL
         AND s.occurred_on BETWEEN c.period_start AND c.period_end
        WHERE s.recorded_at > c.closed_at OR NOT EXISTS (
            SELECT 1 FROM audit_events AS entry
            JOIN audit_events AS closing ON closing.entity_id = c.id
              AND closing.action = 'period.close' AND entry.position < closing.position
            WHERE entry.action LIKE 'settlement.%' AND json_extract(entry.after_json, '$.id') = s.id
              AND json_extract(entry.after_json, '$.occurred_on') = s.occurred_on
        )
        ORDER BY s.occurred_on, s.id
        """
    ).fetchall()
    return Check(
        name="closed_periods_hold_no_settlements",
        description="every settlement in a closed period was recorded before the close",
        passed=not rows,
        checked=int(connection.execute("SELECT count(*) FROM closed_periods").fetchone()[0]),
        failures=tuple(
            f"settlement {row['id']} on {row['occurred_on']} is inside {row['period_id']}"
            for row in rows
        ),
    )


def liability_reads_the_same_way_twice(connection: sqlite3.Connection) -> Check:
    """The day reading at the newest date in the book equals the book itself.

    Two readings of one number have to agree. The book is the lots as they stand, which
    is what the tool bills from; ``liability_as_of`` is what an auditor is shown, and it
    rebuilds the same figure from the issue and its consumptions. On the newest date in
    the ledger there is nothing left to happen, so the two must match: a gap means a lot
    was written around its movement, and every past date inherits the error.
    """
    newest = connection.execute("SELECT max(occurred_on) FROM movements").fetchone()[0]
    if newest is None:
        return Check(
            name="liability_reads_the_same_way_twice",
            description="the day reading and the book agree on the newest date",
            passed=True,
            checked=0,
            failures=(),
        )
    on = date.fromisoformat(str(newest))
    from_the_day = liability_as_of(connection, on=on)
    rows = connection.execute(
        """
        SELECT party_id, type_id, SUM(quantity_outstanding) AS quantity,
               SUM(quantity_outstanding * rate_cents) AS value_cents
        FROM deposit_holdings
        WHERE quantity_outstanding > 0
        GROUP BY party_id, type_id
        """
    ).fetchall()
    from_the_book = {
        (str(row["party_id"]), str(row["type_id"])): (int(row["quantity"]), int(row["value_cents"]))
        for row in rows
    }
    failures: list[str] = []
    for key in sorted(set(from_the_day) | set(from_the_book)):
        day_quantity, day_value = from_the_day.get(key, (0, 0))
        book_quantity, book_value = from_the_book.get(key, (0, 0))
        if (day_quantity, day_value) == (book_quantity, book_value):
            continue
        party_id, type_id = key
        failures.append(
            f"party {party_id} of type {type_id}: the book holds {book_quantity} worth "
            f"{format_cents(book_value)} but the day reading says {day_quantity} worth "
            f"{format_cents(day_value)}"
        )
    return Check(
        name="liability_reads_the_same_way_twice",
        description="the day reading and the book agree on the newest date",
        passed=not failures,
        checked=len(from_the_book),
        failures=tuple(failures),
    )


def cash_reads_the_same_way_twice(connection: sqlite3.Connection) -> Check:
    """The day reading of the cash equals the position, on the newest day in the book.

    ``cash_held_as_of`` is what the month-end reports are built from; ``cash_held`` is
    what the refund guard reads before it hands money back. Both add the same rows, so a
    gap between them means one of the two is reading a different set - and a refund
    allowed on one reading and refused on the other is the kind of difference an operator
    only finds out about at the counter.
    """
    # Read the last recorded cash event, including a loss or recovery, not the newest date in
    # the book: a row dated ahead of the day it was recorded is exactly the kind of edit
    # this check exists to find, and reading the newest date would hide it.
    newest = connection.execute(
        """SELECT MAX(recorded_at) FROM (
               SELECT MAX(recorded_at) AS recorded_at FROM settlements
               UNION ALL
               SELECT MAX(m.recorded_at) FROM movements AS m
               JOIN deposit_forfeitures AS f ON f.id = m.id
           )"""
    ).fetchone()[0]
    if newest is None:
        return Check(
            name="cash_reads_the_same_way_twice",
            description="the day reading of the cash equals the position",
            passed=True,
            checked=0,
            failures=(),
        )
    on = date.fromisoformat(str(newest)[:10])
    failures: list[str] = []
    parties = list_parties(connection)
    for party in parties:
        position_cents = cash_held(connection, party_id=party.id)
        day_cents = cash_held_as_of(connection, on=on, party_id=party.id)
        if position_cents != day_cents:
            failures.append(
                f"{party.code}: the position holds {format_cents(position_cents)} but the day "
                f"reading says {format_cents(day_cents)}"
            )
    return Check(
        name="cash_reads_the_same_way_twice",
        description="the day reading of the cash equals the position",
        passed=not failures,
        checked=len(parties),
        failures=tuple(failures),
    )


def payout_runs_add_up(connection: sqlite3.Connection) -> Check:
    """Every refund run is on the record, and its total is the refunds it carries.

    A run exists to answer one question - did this payout go out, and for how much - and
    it answers it from two places: the audit event written when the run opened, and the
    refunds that carry its identifier. A run whose refunds do not add up to what the
    event recorded is a run that was edited afterwards, and a run with no event is one
    that was written around the tool.
    """
    runs = connection.execute(
        """
        SELECT r.id AS id, r.opened_on AS opened_on,
               COUNT(s.id) AS refunds,
               COALESCE(SUM(s.amount_cents), 0) AS total_cents
        FROM payout_runs AS r
        LEFT JOIN settlements AS s ON s.payout_run_id = r.id
        GROUP BY r.id
        """
    ).fetchall()
    failures: list[str] = []
    for row in runs:
        event = connection.execute(
            """
            SELECT after_json FROM audit_events
            WHERE entity_type = 'payout_run' AND entity_id = ? AND action = 'payout.opened'
            ORDER BY position DESC LIMIT 1
            """,
            (row["id"],),
        ).fetchone()
        if event is None:
            failures.append(f"run {row['id']} has no signed audit event")
            continue
        recorded = _json_field(str(event["after_json"]), "total_cents")
        parties = _json_field(str(event["after_json"]), "parties")
        if recorded != int(row["total_cents"]) or parties != int(row["refunds"]):
            failures.append(
                f"run {row['id']} recorded {parties} refund(s) worth "
                f"{format_cents(recorded)} but carries "
                f"{int(row['refunds'])} worth {format_cents(int(row['total_cents']))}"
            )
    orphans = connection.execute(
        """
        SELECT count(*) FROM settlements
        WHERE payout_run_id IS NOT NULL
          AND payout_run_id NOT IN (SELECT id FROM payout_runs)
        """
    ).fetchone()[0]
    if int(orphans):
        failures.append(f"{int(orphans)} settlement(s) point at a run that does not exist")
    return Check(
        name="payout_runs_add_up",
        description="every refund run is on the record and its total is its refunds",
        passed=not failures,
        checked=len(runs),
        failures=tuple(failures),
    )


def _json_field(payload: str, field: str) -> int:
    """One integer out of the audit event's stored JSON, or zero when it is not there."""
    try:
        parsed = json.loads(payload)
    except ValueError:  # pragma: no cover - the tool always writes valid JSON
        return 0
    value = parsed.get(field) if isinstance(parsed, dict) else None
    return int(value) if isinstance(value, int) else 0


def cap_overrides_are_signed(connection: sqlite3.Connection) -> Check:
    """Every issue let past a cap names who allowed it, and carries a reason.

    The guard was set aside on purpose, so the record of that decision is the whole point
    of allowing it: a movement with a reason and no signer, or a signer and no reason, is
    a decision nobody can be held to.
    """
    rows = connection.execute(
        """
        SELECT id, over_cap_note, over_cap_by FROM movements
        WHERE over_cap_note IS NOT NULL OR over_cap_by IS NOT NULL
        """
    ).fetchall()
    failures: list[str] = []
    for row in rows:
        if row["over_cap_note"] is None:
            failures.append(f"movement {row['id']} names a signer but gives no reason")
        elif row["over_cap_by"] is None:
            failures.append(f"movement {row['id']} went over a cap with nobody's name on it")
        elif (
            connection.execute(
                "SELECT 1 FROM actors WHERE id = ?", (row["over_cap_by"],)
            ).fetchone()
            is None
        ):
            failures.append(f"movement {row['id']} was signed by an actor who is not on file")
    return Check(
        name="cap_overrides_are_signed",
        description="every issue let past a cap names a signer and a reason",
        passed=not failures,
        checked=len(rows),
        failures=tuple(failures),
    )


def reversed_runs_are_corrected(connection: sqlite3.Connection) -> Check:
    """A run that was reversed has a correction for every refund it paid.

    Reversing a run is a promise that the money came back. If one refund in it was never
    corrected the cash position still holds that payment, and the run's own record says it
    was undone - which is the worst of both: an operator reads "reversed" and stops looking.
    """
    reversed_runs = [
        str(row["entity_id"])
        for row in connection.execute(
            """
            SELECT DISTINCT entity_id FROM audit_events
            WHERE entity_type = 'payout_run' AND action = 'payout.reversed'
            """
        ).fetchall()
    ]
    failures: list[str] = []
    for run_id in reversed_runs:
        missing = connection.execute(
            """
            SELECT count(*) FROM settlements AS s
            WHERE s.payout_run_id = ?
              AND s.reverses_settlement_id IS NULL
              AND NOT EXISTS (
                  SELECT 1 FROM settlements AS c WHERE c.reverses_settlement_id = s.id
              )
            """,
            (run_id,),
        ).fetchone()[0]
        if int(missing):
            failures.append(f"run {run_id} was reversed but {int(missing)} refund(s) still stand")
    return Check(
        name="reversed_runs_are_corrected",
        description="a reversed run has a correction for every refund it paid",
        passed=not failures,
        checked=len(reversed_runs),
        failures=tuple(failures),
    )


def reversals_name_their_original(connection: sqlite3.Connection) -> Check:
    """Every correction points at the movement it corrects, in the column and in the text.

    Two records of one fact - the column a report reads and the reference a person reads -
    have to agree. A row that says "reversal of mov-000123" and points nowhere is a
    correction an operator cannot follow, and one that points at a different movement is
    worse: the report and the docket disagree about what was undone.
    """
    rows = connection.execute(
        """
        SELECT id, reference, reverses_movement_id FROM movements
        WHERE reference LIKE 'reversal of %' OR reverses_movement_id IS NOT NULL
        """
    ).fetchall()
    failures: list[str] = []
    for row in rows:
        pointed = row["reverses_movement_id"]
        reference = str(row["reference"] or "")
        if pointed is None:
            failures.append(f"movement {row['id']} says it corrects something but points nowhere")
            continue
        if (
            connection.execute("SELECT 1 FROM movements WHERE id = ?", (pointed,)).fetchone()
            is None
        ):
            failures.append(f"movement {row['id']} corrects {pointed}, which is not on file")
            continue
        if reference.startswith("reversal of ") and reference != f"reversal of {pointed}":
            failures.append(
                f"movement {row['id']} points at {pointed} but its reference says {reference}"
            )
    return Check(
        name="reversals_name_their_original",
        description="every correction points at the movement it corrects",
        passed=not failures,
        checked=len(rows),
        failures=tuple(failures),
    )


def deliveries_follow_their_period(connection: sqlite3.Connection) -> Check:
    """Every recorded handover is dated after the period the statement covers.

    A statement handed over before its period closed describes a period that had not
    happened yet. The write path refuses it, so a row like that means something wrote
    around the rule, and the handover log would then read as if the paperwork went out
    before the figures existed.
    """
    rows = connection.execute(
        """
        SELECT d.id, d.statement_id, d.delivered_on, s.period_end
        FROM statement_deliveries AS d
        JOIN statements AS s ON s.id = d.statement_id
        WHERE d.delivered_on < s.period_end
        """
    ).fetchall()
    total = int(connection.execute("SELECT COUNT(*) FROM statement_deliveries").fetchone()[0])
    failures = [
        f"{row[0]} handed over on {row[2]} but {row[1]} covers up to {row[3]}" for row in rows
    ]
    return Check(
        name="deliveries_follow_their_period",
        description="every handover is dated after the period its statement covers",
        passed=not failures,
        checked=total,
        failures=tuple(failures),
    )


def statement_lines_stay_with_their_party(connection: sqlite3.Connection) -> Check:
    """Every line on a statement is that party's, dated inside its period.

    A statement is a page a customer reads and pays against. A line that belongs to
    another party, or to a day outside the month the page covers, is money charged
    to the wrong account, and nothing downstream can tell: the totals still add up
    because they are the totals of the lines.
    """
    rows = connection.execute(
        """
        SELECT s.id AS statement_id, s.party_id AS party_id,
               l.position AS position, l.movement_id AS movement_id,
               l.occurred_on AS occurred_on,
               s.period_start AS period_start, s.period_end AS period_end,
               m.from_party_id AS from_party_id, m.to_party_id AS to_party_id
        FROM statements AS s
        JOIN statement_lines AS l ON l.statement_id = s.id
        LEFT JOIN movements AS m ON m.id = l.movement_id
        WHERE m.id IS NULL
           OR l.occurred_on < s.period_start
           OR l.occurred_on > s.period_end
           OR (IFNULL(m.from_party_id, '') != s.party_id
               AND IFNULL(m.to_party_id, '') != s.party_id)
        ORDER BY s.id, l.position
        """
    ).fetchall()
    failures = tuple(
        f"{row['statement_id']} line {row['position']}: {row['movement_id']} is not "
        f"{row['party_id']}'s movement on {row['occurred_on']} "
        f"({row['period_start']}..{row['period_end']})"
        for row in rows
    )
    total = connection.execute("SELECT count(*) FROM statement_lines").fetchone()[0]
    return Check(
        name="statement_lines_stay_with_their_party",
        description="every statement line is the party's own, inside the period it covers",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def counts_are_on_the_record(connection: sqlite3.Connection) -> Check:
    """Every count session carries its opening, and its posting when it was posted.

    The session row says who opened and who posted it, but the signed record is what an
    auditor reads back: a count that is not there is a difference nobody can be asked
    about later. The two steps are checked separately because a count waiting to be
    posted is a normal state and only the opening is owed.
    """
    missing = connection.execute(
        """
        SELECT cs.id AS id, cs.status AS status
        FROM count_sessions AS cs
        WHERE NOT EXISTS (
            SELECT 1 FROM audit_events AS a
            WHERE a.entity_type = 'count_session' AND a.entity_id = cs.id
              AND a.action = 'count.open'
        )
        ORDER BY cs.id
        """
    ).fetchall()
    unposted = connection.execute(
        """
        SELECT cs.id AS id
        FROM count_sessions AS cs
        WHERE cs.status = 'posted'
          AND NOT EXISTS (
            SELECT 1 FROM audit_events AS a
            WHERE a.entity_type = 'count_session' AND a.entity_id = cs.id
              AND a.action = 'count.post'
          )
        ORDER BY cs.id
        """
    ).fetchall()
    failures = tuple(f"{row['id']}: no opening on the record" for row in missing) + tuple(
        f"{row['id']}: posted with nothing on the record" for row in unposted
    )
    total = connection.execute("SELECT count(*) FROM count_sessions").fetchone()[0]
    return Check(
        name="counts_are_on_the_record",
        description="every count is signed on the record when it is opened and posted",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def statements_do_not_cover_the_same_days(connection: sqlite3.Connection) -> Check:
    """No customer has two live statements covering the same day.

    The tool refuses an overlap when it issues one, so a pair here was written around it.
    Two live pages for the same days both claim the closing balance, and the customer is
    asked to pay the same deposit twice. Two pages written for two records that were merged
    later are both right: each covers the stock its own record had.
    """
    rows = connection.execute(
        """
        SELECT a.id AS first_id, b.id AS second_id, a.party_id AS party_id,
               a.period_start AS first_start, a.period_end AS first_end,
               b.period_start AS second_start, b.period_end AS second_end
        FROM statements AS a
        JOIN statements AS b
          ON b.party_id = a.party_id
         AND b.id > a.id
         AND b.period_start <= a.period_end
         AND a.period_start <= b.period_end
        WHERE a.superseded_by IS NULL AND b.superseded_by IS NULL
        ORDER BY a.id, b.id
        """
    ).fetchall()
    pages = statement_audit.issued_pages(connection)
    failures = tuple(
        f"{row['party_id']}: {row['first_id']} ({row['first_start']}..{row['first_end']}) "
        f"overlaps {row['second_id']} ({row['second_start']}..{row['second_end']})"
        for row in rows
        if not pages.issued_apart(str(row["first_id"]), str(row["second_id"]))
    )
    total = connection.execute(
        "SELECT count(*) FROM statements WHERE superseded_by IS NULL"
    ).fetchone()[0]
    return Check(
        name="statements_do_not_cover_the_same_days",
        description="no customer has two live statements over the same days",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def promises_are_for_trading_accounts(connection: sqlite3.Connection) -> Check:
    """Every promise still standing is for an active customer and an active type.

    The tool refuses to switch off an account, or retire a type, while a promise stands on
    it. A promise left open against either was written around that refusal, and it holds
    capacity for a pickup nobody is allowed to record.
    """
    rows = connection.execute(
        """
        SELECT r.id AS id, p.code AS party_code, p.active AS party_active,
               t.code AS type_code, t.active AS type_active
        FROM reservations AS r
        JOIN parties AS p ON p.id = r.party_id
        JOIN container_types AS t ON t.id = r.type_id
        WHERE r.status = 'open'
          AND (p.active = 0 OR t.active = 0)
        ORDER BY r.id
        """
    ).fetchall()
    failures = tuple(
        f"{row['id']}: open for {row['party_code']} (active={row['party_active']}) "
        f"on {row['type_code']} (active={row['type_active']})"
        for row in rows
    )
    total = connection.execute(
        "SELECT count(*) FROM reservations WHERE status = 'open'"
    ).fetchone()[0]
    return Check(
        name="promises_are_for_trading_accounts",
        description="every open promise is for an active customer and an active type",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def reversals_follow_what_they_correct(connection: sqlite3.Connection) -> Check:
    """A correction is dated on or after the movement it undoes.

    The tool refuses a reversal dated earlier than its original, because a correction that
    runs backwards is read backwards by every report that puts the pair in date order. A
    row that does it anyway was written around the refusal.
    """
    rows = connection.execute(
        """
        SELECT r.id AS reversal_id, r.occurred_on AS reversal_on,
               o.id AS original_id, o.occurred_on AS original_on
        FROM movements AS r
        JOIN movements AS o ON o.id = r.reverses_movement_id
        WHERE r.occurred_on < o.occurred_on
        ORDER BY r.id
        """
    ).fetchall()
    failures = tuple(
        f"{row['reversal_id']} on {row['reversal_on']} undoes {row['original_id']} "
        f"from {row['original_on']}"
        for row in rows
    )
    total = connection.execute(
        "SELECT count(*) FROM movements WHERE reverses_movement_id IS NOT NULL"
    ).fetchone()[0]
    return Check(
        name="reversals_follow_what_they_correct",
        description="every correction is dated on or after the movement it undoes",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def closed_counts_counted_every_line(connection: sqlite3.Connection) -> Check:
    """A count that was closed has a counted figure on every line.

    Closing freezes the variances, so a line nobody counted has no variance to freeze: the
    session says the site was counted and one type in it never was. The tool refuses the
    close, which makes a row like this one written around it.
    """
    rows = connection.execute(
        """
        SELECT cs.id AS session_id, cl.position AS position, t.code AS type_code
        FROM count_sessions AS cs
        JOIN count_lines AS cl ON cl.session_id = cs.id
        JOIN container_types AS t ON t.id = cl.type_id
        WHERE cs.status IN ('closed', 'posted')
          AND cl.counted_quantity IS NULL
        ORDER BY cs.id, cl.position
        """
    ).fetchall()
    failures = tuple(
        f"{row['session_id']} line {row['position']}: {row['type_code']} was never counted"
        for row in rows
    )
    total = connection.execute(
        "SELECT count(*) FROM count_sessions WHERE status IN ('closed', 'posted')"
    ).fetchone()[0]
    return Check(
        name="closed_counts_counted_every_line",
        description="every count that was closed has a counted figure on every line",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def party_codes_are_unique(connection: sqlite3.Connection) -> Check:
    """No two parties share a code, however it is typed.

    The desk finds a customer by typing the code, and the lookup ignores case. Two rows that
    differ only in case are two accounts one keystroke apart: the stock goes against one and
    the money against the other, and neither statement is right.
    """
    rows = connection.execute(
        """
        SELECT lower(code) AS folded, count(*) AS parties, group_concat(code, ', ') AS codes
        FROM parties
        GROUP BY folded
        HAVING count(*) > 1
        ORDER BY folded
        """
    ).fetchall()
    failures = tuple(f"{row['folded']}: {row['parties']} parties ({row['codes']})" for row in rows)
    total = connection.execute("SELECT count(*) FROM parties").fetchone()[0]
    return Check(
        name="party_codes_are_unique",
        description="no two parties share a code, whatever the case",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def every_type_carries_a_rate(connection: sqlite3.Connection) -> Check:
    """Each container type has a deposit price on file from its first day.

    The price is what an issue opens the lot at. A type with no rate on file prices its
    stock at nothing, so the crates go out and the deposit the customer owes is zero - the
    tool refuses to register a type without one, which makes a row like this one written
    around it.
    """
    rows = connection.execute(
        """
        SELECT t.code AS code
        FROM container_types AS t
        WHERE NOT EXISTS (
            SELECT 1 FROM deposit_rates AS r WHERE r.container_type_id = t.id
        )
        ORDER BY t.code
        """
    ).fetchall()
    failures = tuple(f"{row['code']}: no deposit rate on file" for row in rows)
    total = connection.execute("SELECT count(*) FROM container_types").fetchone()[0]
    return Check(
        name="every_type_carries_a_rate",
        description="every container type has a deposit price on file",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )


def every_change_names_a_signer(connection: sqlite3.Connection) -> Check:
    """Every recorded change names an actor that exists.

    The trail is the control: "who did this" is the whole of what it is for. An event with
    no signer, or one naming an actor that is not on file, is a change nobody can be asked
    about, which is the same as no record at all.
    """
    rows = connection.execute(
        """
        SELECT e.position AS position, e.action AS action
        FROM audit_events AS e
        WHERE COALESCE(TRIM(e.actor_id), '') = ''
           OR NOT EXISTS (SELECT 1 FROM actors AS a WHERE a.id = e.actor_id)
        ORDER BY e.position
        """
    ).fetchall()
    failures = tuple(
        f"event {row['position']}: {row['action']} names no actor on file" for row in rows
    )
    total = connection.execute("SELECT count(*) FROM audit_events").fetchone()[0]
    return Check(
        name="every_change_names_a_signer",
        description="every recorded change names an actor that exists",
        passed=not failures,
        checked=int(total),
        failures=failures,
    )
