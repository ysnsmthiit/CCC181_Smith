# 7-Minute Presentation & Defense Plan — angOrderQ

**Initial Presentation (Web App & REST API):** Wednesday, December 2, 2026 (7 minutes)  
**Final Demonstration (+ Flutter Mobile App):** Wednesday, December 16, 2026 (adds 2–3 minutes showing the Flutter mobile client consuming `/api/v1` plus updates from December 2 feedback)

---

## 1. Minute-by-Minute Walkthrough Plan (7 Minutes)

| Time | Part | What I Will Show Live |
| --- | --- | --- |
| **1 min** | **Problem** | Introduce *Ate Gina's Food Stall*: customers (**Marco**, student between classes) hate standing in grill smoke waiting for shouted numbers, while **Ate Gina** needs high-contrast, fat-finger controls and rush metrics. State MVP (`FR-01`–`FR-03`, `FR-05`–`FR-08`, `FR-10`). |
| **2 min** | **User flow** | Open `/join` in narrow phone view -> join *Meals & Combos* (`Take-out`) -> show `/queue/<id>` live window-function position (*"You are number 2 of 2 in line"*) and Live Claim Board -> switch to `/staff`, click **Call next: Meals & Combos**, watch phone tab auto-update within 10s, then click **Served**. |
| **1 min** | **Data** | Show Week 4 ERD (`users` 1:N `tickets`, `services` 1:N `tickets`), run `SELECT * FROM tickets LIMIT 5;` and `\d tickets` in `psql` (pointing out the 3 indexes), then open `/staff/reports` to show the 7-day summary, 0-ticket category preservation, and Dine-in vs. Take-out turnaround. |
| **2 min** | **API** | Show `docs/api.md`, run `npx newman run docs/week6/angorderq.postman_collection.json` in PowerShell (`21 requests, 44 assertions, 0 failed`), then send one deliberate failing `PATCH /api/v1/tickets/<id>` (`waiting` -> `served`) in Postman to demonstrate `409 Conflict` JSON error handling. |
| **1 min** | **Code** | Walk through `call_next()` (`with_for_update(skip_locked=True)`) and `POSITION` (`ROW_NUMBER()` inside a CTE) in `queries.py`, plus `update_ticket()` state machine validation in `api.py`. |

---

## 2. Failure & Backup Plan

1. **Before my turn:** Boot Docker Desktop (`docker compose up -d`), confirm `angorderq-db` is `healthy`, seed realistic sample rows, verify `http://127.0.0.1:5000/staff/reports` and `/api/v1/services` respond in < 50 ms, and keep a clean PowerShell tab pre-typed with `npx newman run docs/week6/angorderq.postman_collection.json`.
2. **If Wi-Fi or CDN drops:** Everything runs locally (`localhost:5000` + local Docker PostgreSQL + local Newman CLI). Keep `docs/week6/screenshots/` and `docs/week6/test-output.txt` open in VS Code tabs so every screen and test result can still be shown offline without delay.

---

## 3. Practised Defense Q&A

### Data (`models.py`)
- **Why these tables and keys? What happens on delete?**
  "We normalized data into `users`, `services`, and `tickets` so repeat customers like Marco (`users.email` `UNIQUE`) link many orders to one profile instead of duplicating names and emails on every row. Both `tickets.user_id` and `tickets.service_id` use `ON DELETE RESTRICT` so staff cannot accidentally wipe historical order records by deleting a customer or food category—instead, categories have an `active` boolean toggle."

### Queries & Indexes (`queries.py`, `models.py`)
- **Walk me through the dashboard join. Why did you need a CTE for queue position?**
  "`WAITING_LIST` joins `tickets`, `users`, and `services` in one query, dropping `/staff` from `9` queries (an N+1 loop) down to `2` fixed queries regardless of queue length. For queue position, SQL runs `WHERE` before window functions—if we filtered `WHERE id = :ticket_id` without the `WITH line AS (...)` CTE, only one row would enter `ROW_NUMBER()` and every customer would falsely see `#1 of 1`."
- **Where is your index used, and why not index every column?**
  "`ix_tickets_waiting` is a partial composite index on `(service_id, created_at) WHERE status = 'waiting'`. On 200,005 rows, `EXPLAIN ANALYZE` switched from a `19.621 ms` `Seq Scan` to a `6.211 ms` `Bitmap Index Scan` (**3.16x faster**). We don't index every column because each index consumes storage and slows down `INSERT` and `UPDATE` writes."

### Concurrency (`queries.py` — `call_next`)
- **What if two staff press Call Next at the exact same moment?**
  "`call_next()` uses `FOR UPDATE SKIP LOCKED`. When Ate Gina's counter tablet locks the oldest waiting row, her cook's grill tablet does not wait or read the same row—PostgreSQL skips the locked row and immediately assigns the next waiting customer, preventing double-calls."

### API Design (`api.py`)
- **Why `400` vs `422` vs `409`? Why `PATCH` and not `PUT`?**
  "`400` means malformed JSON syntax or an unknown query filter; `422` means valid JSON syntax with invalid field values (like an invalid email or negative prep minutes); `409` means valid data that conflicts with current database state (like jumping a ticket straight from `waiting` to `served` without calling it first). We use `PATCH` rather than `PUT` because we are applying a partial update (`{"status": "called"}`) rather than replacing every field on the ticket resource."

### Validation (`api.py`)
- **What stops bad data if someone skips your HTML form?**
  "Clients can always be bypassed with `curl`, Postman, or a buggy mobile build. Every write route in `api.py` validates types, string lengths, active foreign keys, and allowed `NEXT` state transitions on the server, backed up by PostgreSQL `NOT NULL`, `UNIQUE`, `FOREIGN KEY`, and `CHECK` constraints as the final gate."

### Process (GitHub)
- **Show the issue, branch, and pull request for this feature.**
  "All Week 6 work is tracked under **Issue #5** (`MVP` milestone), developed in incremental checkpoint commits on branch `feature/week6-api`, verified via automated Newman tests, and merged into `main` via Pull Request with tag `week6`."
