"""Reconcile legacy scrap and keep the evidence behind new promise closures."""

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=31,
    name="stock_and_promises",
    statements=(
        """CREATE TABLE legacy_scrap (
            movement_id TEXT PRIMARY KEY REFERENCES movements(id),
            from_yard INTEGER NOT NULL CHECK(from_yard >= 0)
        )""",
        # Track each old exit against the waiting stock available at that point.
        # A legacy release cannot consume a later delivery of damaged stock.
        """
        WITH RECURSIVE ordered AS (
            SELECT m.id, m.type_id, m.kind, m.quantity,
                   ROW_NUMBER() OVER (PARTITION BY m.type_id ORDER BY m.occurred_on, m.id) AS n
            FROM movements m JOIN container_types t ON t.id=m.type_id
            WHERE t.tracking='pooled' AND m.kind IN ('damage','release','scrap')
        ), steps(type_id,n,waiting) AS (
            SELECT DISTINCT type_id,0,0 FROM ordered
            UNION ALL
            SELECT o.type_id,o.n,MAX(0,s.waiting +
                CASE WHEN o.kind='damage' THEN o.quantity ELSE -o.quantity END)
            FROM steps s JOIN ordered o ON o.type_id=s.type_id AND o.n=s.n+1
        )
        INSERT INTO legacy_scrap
        SELECT o.id,MAX(0,o.quantity-s.waiting) FROM ordered o
        JOIN steps s ON s.type_id=o.type_id AND s.n=o.n-1 WHERE o.kind='scrap'
        """,
        """
        UPDATE pool_balances AS b SET quantity=quantity+COALESCE((
            SELECT SUM(m.quantity-l.from_yard) FROM legacy_scrap l
            JOIN movements m ON m.id=l.movement_id WHERE m.type_id=b.type_id
        ),0) WHERE party_id IS NULL
        """,
        # Existing sheets have only their frozen reading, or the latest open draft.
        """CREATE TABLE count_readings (
            session_id TEXT NOT NULL REFERENCES count_sessions(id),
            type_id TEXT NOT NULL REFERENCES container_types(id),
            recorded_on TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            PRIMARY KEY(session_id,type_id,recorded_on)
        )""",
        """INSERT INTO count_readings
           SELECT l.session_id,l.type_id,substr(COALESCE(c.closed_at,c.opened_at),1,10),
                  l.counted_quantity
           FROM count_lines l JOIN count_sessions c ON c.id=l.session_id
           WHERE l.counted_quantity IS NOT NULL""",
        "ALTER TABLE movements ADD COLUMN over_promise_note TEXT",
        "ALTER TABLE reservations ADD COLUMN movement_id TEXT REFERENCES movements(id)",
        "ALTER TABLE reservations ADD COLUMN by_hand INTEGER NOT NULL DEFAULT 0 "
        "CHECK(by_hand IN (0,1))",
        "CREATE UNIQUE INDEX reservation_issue ON reservations(movement_id)",
        """UPDATE reservations SET movement_id=substr(close_note,11)
           WHERE status='fulfilled' AND close_note LIKE 'issued as mov-%'
           AND EXISTS (SELECT 1 FROM movements m WHERE 'issued as '||m.id=reservations.close_note
               AND m.kind='issue' AND m.to_party_id=reservations.party_id
               AND m.type_id=reservations.type_id)
           AND (SELECT COUNT(*) FROM reservations r
                WHERE r.close_note=reservations.close_note)=1""",
    ),
)
