# Week 6 Report: Advanced Queries, Operational Reports, and REST API for angOrderQ

## 1. Title Details

- **Application Name:** angOrderQ
- **Setting:** Local food stalls, campus kiosks, and pop-up food vendors (modeled around *Ate Gina's Food Stall*)
- **Student Name:** Yaseen P. Smith
- **Student ID:** 2024-1729
- **Section:** CS3A
- **Date:** December 2, 2026
- **Pull Request:** [PR #6: Week 6: queries, reports and REST API for angOrderQ](https://github.com/ysnsmthiit/CCC181_Smith/pull/6) (Closes Issue #5)

---

## 2. Plan

Before writing SQL or route handlers, all database questions and `/api/v1` endpoints were mapped to functional and non-functional requirements in [`docs/week6/plan.md`](plan.md), and full request/response contracts are maintained in [`docs/api.md`](../api.md).

- **Database Questions Planned:** 6 analytical and operational queries serving waiting customer **Marco** (exact category queue position) and stall operator **Ate Gina** (single-query active queue board, long-wait alerts, 7-day outcome summary, daily category breakdown including empty categories, and Dine-in vs. Take-out kitchen packaging turnaround).
- **REST API Planned:** 9 versioned JSON endpoints under `/api/v1` covering both `tickets` (queue lifecycle CRUD + concurrency-safe `call-next`) and the food-stall setting resource `services` (listing, creating, and updating food categories and prep times).

---

## 3. Queries

Full verification logs are recorded in [`docs/week6/queries.md`](queries.md). Every parameterized query in `queries.py` uses `sqlalchemy.text()` with bound parameters and zero f-strings.

### 3a. Multi-Table JOIN & Long-Wait Scalar Subquery (`FR-05`, `FR-08`)
Replaces Week 4 ORM lazy loading on `/staff` (`9` `SELECT` statements for `4` tickets down to **`2` fixed `SELECT` statements** total) and flags waiting customers who have waited longer than the historical average wait time:

```sql
SELECT t.id,
       t.number,
       u.name       AS customer,
       u.email      AS email,
       s.name       AS category,
       t.service_id,
       t.order_type,
       t.status,
       t.created_at,
       (t.status = 'waiting' AND t.created_at < now() - (
           SELECT AVG(called_at - created_at)
           FROM tickets
           WHERE called_at IS NOT NULL
       )) AS waiting_long
FROM tickets t
JOIN users u    ON u.id = t.user_id
JOIN services s ON s.id = t.service_id
WHERE t.status IN ('waiting', 'called')
  AND (CAST(:service_id AS integer) IS NULL OR t.service_id = :service_id)
ORDER BY t.created_at, t.id;
```

![Staff Order Board with 3-Table JOIN and Waiting Long Badge](screenshots/staff-board.jpeg)

---

### 3b. Queue Position Window Function in a CTE (`FR-02`)
Computes deterministic per-category queue position (`ORDER BY created_at, id`) on `/queue/<id>` and `/queue/<id>/status.json`:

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

![Customer Ticket View Showing Window Function Queue Position](screenshots/ticket-position.jpeg)

---

### 3c. Operational Reports: 7-Day CTE Summary, Category `LEFT JOIN`, and Persona Report (`FR-08`, `FR-09`, `FR-13`)

**1. Last 7 Days Summary (`GROUP BY`, `FILTER`, CTE in `Asia/Manila`):**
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
SELECT day, joined, served, no_show, cancelled,
       ROUND(100.0 * served / joined, 1) AS served_pct
FROM daily
ORDER BY day DESC
LIMIT 7;
```

**2. Today by Food Category (`LEFT JOIN` with date condition in `ON` to preserve `0`-ticket categories):**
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

**3. Ate Gina's Custom Report — Dine-in vs. Take-out Turnaround (`FR-08`, `FR-13`):**
```sql
SELECT order_type,
       COUNT(*)                   AS total_orders,
       AVG(served_at - called_at) AS avg_prep_time
FROM tickets
WHERE served_at IS NOT NULL
GROUP BY order_type
ORDER BY order_type;
```

![Operational Reports Page](screenshots/reports.jpeg)

---

## 4. Correctness

Verified against a hand-counted dataset of **5 orders created on the same day** (`3` in *Meals & Combos*, `2` in *Drinks & Beverages*, `0` in *Snacks & Sides*; `2` called and served across `1` Dine-in and `1` Take-out; `1` cancelled):

| Query | Expected (by hand) | Actual (`/staff/reports`) | Match? |
| --- | --- | --- | --- |
| Daily summary, today | Joined: `5`, Served: `2`, No-Show: `0`, Cancelled: `1`, Served %: `40.0%` | Joined: `5`, Served: `2`, No-Show: `0`, Cancelled: `1`, Served %: `40.0%` | ✓ Yes |
| Today by food category | Meals & Combos: `3`, Drinks & Beverages: `2`, Snacks & Sides: `0` (`—`) | Meals & Combos: `3`, Drinks & Beverages: `2`, Snacks & Sides: `0` (`—`) | ✓ Yes |
| Dine-in vs. Take-out turnaround | Dine-in: `1` completed (`3 min 0 sec`), Take-out: `1` completed (`5 min 0 sec`) | Dine-in: `1` completed (`3 min 0 sec`), Take-out: `1` completed (`5 min 0 sec`) | ✓ Yes |

---

## 5. Concurrency

Full terminal transcripts are documented in [`docs/week6/concurrency.md`](concurrency.md).

- **Two-Terminal `psql` Test:** Opening `BEGIN; SELECT id, number FROM tickets WHERE service_id = 1 AND status = 'waiting' ORDER BY created_at, id LIMIT 1 FOR UPDATE;` in Terminal 1 locked ticket `#104` (`id = 4`) and caused Terminal 2 to block until `COMMIT;`. Repeating with `FOR UPDATE SKIP LOCKED` caused Terminal 2 to immediately skip locked row `id = 4` and return the next waiting order `#105` (`id = 5`) with zero blocking.
- **Races Prevented in `angOrderQ`:**
  1. **Simultaneous "Call Next" across counter & grill tablets:** Protected by `.with_for_update(skip_locked=True)` in `queries.call_next(service_id)` (shared by both `POST /staff/call-next` and `POST /api/v1/services/<id>/call-next`).
  2. **Concurrent duplicate customer registration (`FR-10`):** Protected by PostgreSQL's `UNIQUE` B-tree constraint (`users_email_key`) plus `IntegrityError` session rollback.

---

## 6. Performance

Full benchmark plans on `200,005` rows across `90` days are documented in [`docs/week6/performance.md`](performance.md). Three indexes were added via Alembic migration [`833bb1f9d74f_add_ticket_indexes.py`](../../migrations/versions/833bb1f9d74f_add_ticket_indexes.py): `ix_tickets_user_id`, `ix_tickets_created_at`, and partial composite `ix_tickets_waiting` (`ON tickets (service_id, created_at) WHERE status = 'waiting'`).

### Before Index (`Seq Scan` — `19.621 ms`)
```text
 Sort  (cost=5350.97..5367.58 rows=6645 width=12) (actual time=18.942..19.243 rows=6656 loops=1)
   Sort Key: created_at, id
   Sort Method: quicksort  Memory: 401kB
   ->  Seq Scan on tickets  (cost=0.00..4929.07 rows=6645 width=12) (actual time=0.014..17.232 rows=6656 loops=1)
         Filter: ((service_id = 1) AND ((status)::text = 'waiting'::text))
         Rows Removed by Filter: 193349
 Planning Time: 0.430 ms
 Execution Time: 19.621 ms
```

### After Index (`Bitmap Index Scan on ix_tickets_waiting` — `6.211 ms`)
```text
 Sort  (cost=2618.40..2635.22 rows=6731 width=12) (actual time=5.437..5.773 rows=6656 loops=1)
   Sort Key: created_at, id
   Sort Method: quicksort  Memory: 401kB
   ->  Bitmap Heap Scan on tickets  (cost=160.45..2190.42 rows=6731 width=12) (actual time=0.979..4.004 rows=6656 loops=1)
         Recheck Cond: ((service_id = 1) AND ((status)::text = 'waiting'::text))
         Heap Blocks: exact=1865
         ->  Bitmap Index Scan on ix_tickets_waiting  (cost=0.00..158.77 rows=6731 width=0) (actual time=0.744..0.745 rows=6656 loops=1)
               Index Cond: (service_id = 1)
 Planning Time: 0.636 ms
 Execution Time: 6.211 ms
```

**What Changed:** PostgreSQL eliminated the full-table scan (`193,349` discarded rows -> `0` discarded rows) and cut execution time from **`19.621 ms` to `6.211 ms` (3.16x faster, 68.3% reduction)**.

---

## 7. API

Documented in full in [`docs/api.md`](../api.md) and implemented in [`api.py`](../../api.py).

| Method and path | Purpose | Success | Errors | Requirement |
| --- | --- | --- | --- | --- |
| `GET /api/v1/services` | List active food categories (or all when `?include_inactive=true`) | 200 | 405 | FR-01, FR-12 |
| `POST /api/v1/services` | Create a new food category *(setting resource)* | 201 | 400, 409, 422 | FR-12 |
| `PATCH /api/v1/services/{id}` | Update category name, `avg_minutes`, or toggle `active` *(setting resource)* | 200 | 400, 404, 409, 422 | FR-12 |
| `GET /api/v1/tickets` | List tickets filtered by `status` and optional `service_id`, paginated | 200 | 400 | FR-05 |
| `POST /api/v1/tickets` | Join the order queue | 201 | 400, 422 | FR-01, FR-08, FR-10 |
| `GET /api/v1/tickets/{id}` | Read one ticket with live `position` and `in_line` | 200 | 404 | FR-02 |
| `PATCH /api/v1/tickets/{id}` | Transition ticket status via state machine | 200 | 400, 404, 409, 422 | FR-03, FR-06, FR-07 |
| `DELETE /api/v1/tickets/{id}` | Permanently delete a mistaken or test ticket | 204 | 404 | FR-14 |
| `POST /api/v1/services/{id}/call-next` | Concurrency-safely call the oldest waiting ticket for a category | 200 | 404, 409 | FR-06, NFR-02 |

### Example API Success Response (`200 OK`)
![API Success Response](screenshots/api-success.jpeg)

### Example API Error Response (`404 Not Found` Uniform Problem JSON)
![API Error Response](screenshots/api-error.jpeg)

---

## 8. Tests

The automated Postman v2.1 test suite is committed at [`docs/week6/angorderq.postman_collection.json`](angorderq.postman_collection.json) with full CLI execution output in [`docs/week6/test-output.txt`](test-output.txt). All **21 requests** and **44 assertions** (covering both success and failure cases for every endpoint) passed with **0 failures**:

![Newman Postman Collection Runner Results](screenshots/postman-runner.png)

---

## 9. Reflection

- **What was hardest this week:** Keeping timezone boundaries (`AT TIME ZONE 'Asia/Manila'`), `LEFT JOIN` filter placement (`ON` vs. `WHERE`), and window-function CTE scoping straight at the same time—especially realizing why filtering `WHERE id = :ticket_id` outside a CTE collapses `ROW_NUMBER()` to `1` and why leftover references to `ticket.number` (`101`) vs. primary key `ticket.id` (`1`) must stay cleanly separated across URLs and API paths.
- **One API improvement before building the Week 7 Flutter app:** Right now `GET /api/v1/tickets` calls `queue_position(t.id)` once per returned item, and the mobile Live Claim Board (`FR-04`) needs both `waiting` and `called` ticket numbers together. Before connecting Flutter, I would compute `position` directly inside the list query with one window function and add a lightweight `GET /api/v1/board` summary endpoint (or allow `?status=waiting,called`) so the mobile client can refresh both *Preparing* and *Now Serving* columns in a single HTTP request.

---

## 10. Declaration

AI coding assistant (Google Antigravity) was consulted as an interactive tutor for SQL window-function/CTE explanations, debugging Postman/Newman runner configuration, and structuring documentation tables.
