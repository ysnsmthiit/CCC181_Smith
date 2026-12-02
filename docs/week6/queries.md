# Week 6 SQL Queries & Verification — angOrderQ

## 1. Staff Order Board Multi-Table JOIN (Part 2 — FR-05, FR-08)

### SQL Query (`queries.py` — `WAITING_LIST`)
```sql
SELECT t.id,
       t.number,
       u.name       AS customer,
       u.email      AS email,
       s.name       AS category,
       t.service_id,
       t.order_type,
       t.status,
       t.created_at
FROM tickets t
JOIN users u    ON u.id = t.user_id
JOIN services s ON s.id = t.service_id
WHERE t.status IN ('waiting', 'called')
  AND (CAST(:service_id AS integer) IS NULL OR t.service_id = :service_id)
ORDER BY t.created_at, t.id;
```

### N+1 Elimination (`SQLALCHEMY_ECHO=1` Check)
| Metric | Before (Week 4 ORM Lazy Loading) | After (Week 6 3-Table JOIN) |
| --- | --- | --- |
| Active tickets on `/staff` | **4** | **4** |
| `SELECT` statements per `/staff` load | **9 queries** (`1` on `tickets` + `1` on `services` + `3` per-category `COUNT`s + `4` lazy-loaded `SELECT FROM users` per ticket) | **2 queries** (`1` `WAITING_LIST` 3-table JOIN + `1` `SERVICE_COUNTS` category filter query) |

### Row-Count Integrity Check
- `psql` check (`SELECT count(*) FROM tickets WHERE status IN ('waiting', 'called');`): **4 rows**
- `/staff` dashboard `Orders (4)` count: **4 rows**
- **Result:** Exact match — the inner joins across `tickets`, `users`, and `services` neither dropped nor duplicated any ticket rows.

---

## 2. Queue Position Window Function (Part 3 — FR-02)

### SQL Query (`queries.py` — `POSITION`)
```sql
WITH line AS (
    SELECT id,
           ROW_NUMBER() OVER (
               PARTITION BY service_id
               ORDER BY created_at, id
           ) AS position,
           COUNT(*) OVER (PARTITION BY service_id) AS in_line
    FROM tickets
    WHERE status = 'waiting'
)
SELECT position, in_line FROM line WHERE id = :ticket_id;
```

### Design & Verification Notes
- `PARTITION BY service_id` computes independent queue lines per food category (`Meals & Combos`, `Drinks & Beverages`, `Snacks & Sides`).
- `ORDER BY created_at, id` guarantees deterministic ordering even when two orders arrive in the same millisecond.
- Wrapping the window functions inside the `line` CTE ensures PostgreSQL numbers all waiting orders first before filtering `WHERE id = :ticket_id`.

---

## 3. Daily Summary Report — CTE & `FILTER` Aggregate (Part 4a — FR-13)

### SQL Query (`queries.py` — `DAILY_SUMMARY`)
```sql
WITH daily AS (
    SELECT (created_at AT TIME ZONE 'Asia/Manila')::date AS day,
           COUNT(*)                                        AS joined,
           COUNT(*) FILTER (WHERE status = 'served')       AS served,
           COUNT(*) FILTER (WHERE status = 'no-show')      AS no_show,
           COUNT(*) FILTER (WHERE status = 'cancelled')    AS cancelled
    FROM tickets
    GROUP BY 1
)
SELECT day,
       joined,
       served,
       no_show,
       cancelled,
       ROUND(100.0 * served / joined, 1) AS served_pct
FROM daily
ORDER BY day DESC
LIMIT 7;
```

---

## 4. Today by Food Category — `LEFT JOIN` & Interval `AVG` (Part 4b — FR-09, FR-13)

### SQL Query (`queries.py` — `SERVICES_TODAY`)
```sql
SELECT s.name,
       COUNT(t.id)                     AS tickets,
       AVG(t.called_at - t.created_at) AS avg_wait
FROM services s
LEFT JOIN tickets t
       ON t.service_id = s.id
      AND (t.created_at AT TIME ZONE 'Asia/Manila')::date
          = (now() AT TIME ZONE 'Asia/Manila')::date
GROUP BY s.name
ORDER BY tickets DESC, s.name;
```

*Note:* Placing the Philippine date filter inside `ON` (rather than `WHERE`) preserves food categories with `0` orders today (`COUNT(t.id)` skips `NULL` join rows instead of counting `1`).

---

## 5. Long-Wait Flag — Scalar Subquery (Part 4c — FR-05)

### SQL Snippet (`queries.py` — inside `WAITING_LIST`)
```sql
(t.status = 'waiting' AND t.created_at < now() - (
    SELECT AVG(called_at - created_at)
    FROM tickets
    WHERE called_at IS NOT NULL
)) AS waiting_long
```

---

## 6. Staff Persona Report — Dine-in vs. Take-out Turnaround (Part 4d — FR-08, FR-13)

### SQL Query (`queries.py` — `ORDER_TYPE_TURNAROUND`)
```sql
SELECT order_type,
       COUNT(*)                   AS total_orders,
       AVG(served_at - called_at) AS avg_prep_time
FROM tickets
WHERE served_at IS NOT NULL
GROUP BY order_type
ORDER BY order_type;
```

---

## 7. Hand-Calculated Correctness Check (Part 4e)

Starting from a clean ticket table, created **5 tickets today (`2026-12-01`)** across two categories (`3` in *Meals & Combos*, `2` in *Drinks & Beverages*, leaving `0` in *Snacks & Sides*), called and served **2** of them (`1` Dine-in, `1` Take-out), and cancelled **1**:

| Query | Expected (by hand) | Actual (`/staff/reports`) | Match? |
| --- | --- | --- | --- |
| Daily summary, today (`2026-12-01`) | Joined: `5`, Served: `2`, No-Show: `0`, Cancelled: `1`, Served %: `40.0%` | Joined: `5`, Served: `2`, No-Show: `0`, Cancelled: `1`, Served %: `40.0%` | ✓ Yes |
| Today by food category (`2026-12-01`) | Meals & Combos: `3`, Drinks & Beverages: `2`, Snacks & Sides: `0` (`—`) | Meals & Combos: `3`, Drinks & Beverages: `2`, Snacks & Sides: `0` (`—`) | ✓ Yes |
| Dine-in vs. Take-out turnaround | Dine-in: `1` completed, Take-out: `1` completed | Dine-in: `1` completed, Take-out: `1` completed | ✓ Yes |