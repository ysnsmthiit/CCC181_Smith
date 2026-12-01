# Week 6 Index & Query Performance Benchmark — angOrderQ

## 1. Benchmark Setup (`200,005` Tickets Across `90` Days)
Seeded `50` test customers and `200,000` synthetic ticket rows distributed across all three food categories (`Meals & Combos`, `Drinks & Beverages`, `Snacks & Sides`) and statuses (`waiting`, `served`, `no-show`, `cancelled`) over a 90-day window, followed by `ANALYZE tickets;`.

### Profiled Query
```sql
EXPLAIN ANALYZE
SELECT id FROM tickets
WHERE service_id = 1 AND status = 'waiting'
ORDER BY created_at, id;
```

---

## 2. Before Indexes (`Seq Scan`)

```text
                                                   QUERY PLAN
------------------------------------------------------------------------------------------------------------------
 Sort  (cost=5350.97..5367.58 rows=6645 width=12) (actual time=18.942..19.243 rows=6656 loops=1)
   Sort Key: created_at, id
   Sort Method: quicksort  Memory: 401kB
   ->  Seq Scan on tickets  (cost=0.00..4929.07 rows=6645 width=12) (actual time=0.014..17.232 rows=6656 loops=1)
         Filter: ((service_id = 1) AND ((status)::text = 'waiting'::text))
         Rows Removed by Filter: 193349
 Planning Time: 0.430 ms
 Execution Time: 19.621 ms
(8 rows)
```

---

## 3. Indexes Added via Alembic Migration (`models.py`)

| Index Name | Target Columns & Predicate | Query Served | Rationale |
| --- | --- | --- | --- |
| `ix_tickets_user_id` | `tickets (user_id)` | `WAITING_LIST` 3-table `JOIN` | PostgreSQL does not automatically index foreign keys; speeds up joining `tickets` to `users`. |
| `ix_tickets_waiting` | `tickets (service_id, created_at) WHERE status = 'waiting'` | Queue line, `POSITION` window function, `call_next` | **Partial** (excludes 90%+ historical served/cancelled rows) and **composite** (equality `service_id` first, sort key `created_at` second). |
| `ix_tickets_created_at` | `tickets (created_at)` | `DAILY_SUMMARY` & `SERVICES_TODAY` | Accelerates date-range filtering and grouping across historical orders. |

---

## 4. After Indexes (`Bitmap Index Scan on ix_tickets_waiting`)

```text
                                                               QUERY PLAN
-----------------------------------------------------------------------------------------------------------------------------------------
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
(10 rows)
```

---

## 5. Plan Comparison & Analysis

| Metric | Before Index | After Index | Improvement |
| --- | --- | --- | --- |
| Scan Strategy | `Seq Scan on tickets` | `Bitmap Index Scan on ix_tickets_waiting` | Eliminated full-table scan |
| Non-Matching Rows Discarded | `193,349` rows | `0` rows | No wasted reads on historical rows |
| Planner Total Cost | `5367.58` | `2635.22` | **50.9% lower cost** |
| Execution Time | **`19.621 ms`** | **`6.211 ms`** | **3.16x faster (68.3% reduction)** |

Before adding `ix_tickets_waiting`, PostgreSQL performed a full sequential scan across all `200,005` rows and discarded `193,349` non-matching rows in `19.621 ms`. After applying the partial composite index migration, the planner switched to a `Bitmap Index Scan on ix_tickets_waiting` (`Index Cond: (service_id = 1)`), locating all `6,656` waiting rows in `0.745 ms` and cutting total execution time down to `6.211 ms` (**3.16x faster**). In live food-stall production—where only 5 to 25 orders are `'waiting'` at any moment while 99.9% of historical rows are `'served'`—this partial index remains tiny in RAM and executes in sub-millisecond time without penalizing updates on completed orders.