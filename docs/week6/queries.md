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