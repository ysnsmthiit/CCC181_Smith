# Week 6 Transaction & Concurrency Safety — angOrderQ

## 1. Two-Terminal Row-Locking Test (`FOR UPDATE` vs. `FOR UPDATE SKIP LOCKED`)

Tested in two parallel `psql` sessions connected to `angorderq-db` (`docker compose exec db psql -U angorderq -d angorderq`) with two waiting tickets in `Meals & Combos` (`service_id = 1`: ticket `id = 4` `#104` and ticket `id = 5` `#105`).

### Test A: Plain `FOR UPDATE` (Blocks Second Staff Member)

**Terminal 1 (Ate Gina — Counter Tablet):**
```text
angorderq=# BEGIN;
BEGIN
angorderq=*# SELECT id, number FROM tickets WHERE service_id = 1 AND status = 'waiting'
angorderq-*# ORDER BY created_at, id LIMIT 1 FOR UPDATE;
 id | number
----+--------
  4 |    104
(1 row)
```

**Terminal 2 (Helper Cook — Grill Station):**
```text
angorderq=# BEGIN;
BEGIN
angorderq=*# SELECT id, number FROM tickets WHERE service_id = 1 AND status = 'waiting'
angorderq-*# ORDER BY created_at, id LIMIT 1 FOR UPDATE;
-- [HANGS / BLOCKS waiting on Terminal 1's row lock on id = 4]
```

Once `COMMIT;` is executed in **Terminal 1**, **Terminal 2** immediately unblocks (if Terminal 1 updated `status = 'called'`, Terminal 2 re-evaluates and stalls until Terminal 1 finishes; if Terminal 1 only read and committed without updating, both terminals saw `id = 4`).

---

### Test B: `FOR UPDATE SKIP LOCKED` (Non-Blocking Concurrent Call Next)

**Terminal 1 (Ate Gina — Counter Tablet):**
```text
angorderq=# BEGIN;
BEGIN
angorderq=*# SELECT id, number FROM tickets WHERE service_id = 1 AND status = 'waiting'
angorderq-*# ORDER BY created_at, id LIMIT 1 FOR UPDATE SKIP LOCKED;
 id | number
----+--------
  4 |    104
(1 row)
```

**Terminal 2 (Helper Cook — Grill Station, run while Terminal 1 is still open):**
```text
angorderq=# BEGIN;
BEGIN
angorderq=*# SELECT id, number FROM tickets WHERE service_id = 1 AND status = 'waiting'
angorderq-*# ORDER BY created_at, id LIMIT 1 FOR UPDATE SKIP LOCKED;
 id | number
----+--------
  5 |    105
(1 row)
```

**Terminal 1 & Terminal 2 cleanup:**
```text
angorderq=*# COMMIT;
COMMIT
```

**Result:** Terminal 2 did **not** wait or collide with Terminal 1 — PostgreSQL skipped locked row `id = 4` (`#104`) and immediately returned the next waiting order `id = 5` (`#105`).

---

## 2. Implementation in Flask (`queries.py` — `call_next`)

```python
def call_next(service_id):
    """Call the oldest waiting ticket for a food category. Two staff can never get the same one."""
    stmt = (
        db.select(Ticket)
        .filter_by(service_id=service_id, status="waiting")
        .order_by(Ticket.created_at, Ticket.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    t = db.session.scalars(stmt).first()
    if t is None:
        return None
    t.status = "called"
    t.called_at = db.func.now()
    db.session.commit()
    return t
```

Both `POST /staff/call-next` (web dashboard) and `POST /api/v1/services/<id>/call-next` (REST API) share this exact short transaction, releasing the row lock immediately on `db.session.commit()`.

---

## 3. Domain Race Condition in `angOrderQ` & How It Is Prevented

### Race 1: Two Cooks Pressing "Call Next" During Lunch Rush
At Ate Gina's stall, Ate Gina works the pickup counter tablet while her assistant works the fryer/grill tablet. Without row locking, if both tap **Call Next: Meals & Combos** at the exact same millisecond, both requests read `#104` before either writes `status = 'called'`, causing `#104` to be shouted twice while `#105` waits unnecessarily.
- **Protection:** **Row-level lock (`FOR UPDATE SKIP LOCKED`)** inside `call_next(service_id)`. The first transaction locks `#104`; the simultaneous second transaction skips `#104` without blocking and claims `#105`.

### Race 2: Repeat Customer Submitting Two Orders Simultaneously with the Same New Email (`FR-10`)
If Marco double-taps from two browser tabs (or mobile + web) using a brand-new email address `marco@campus.edu` at the exact same instant, two concurrent `POST /join` or `POST /api/v1/tickets` requests both check `SELECT ... FROM users WHERE email = 'marco@campus.edu'`, see `None`, and attempt to `INSERT` the same email.
- **Protection:** **`UNIQUE` constraint (`users_email_key` on `users.email`) + `IntegrityError` rollback handler**. PostgreSQL's unique B-tree index atomically rejects the second duplicate insert so duplicate customer profiles can never be created.
