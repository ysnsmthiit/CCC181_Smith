# Week 6 Query & REST API Plan — angOrderQ

**Setting:** Local food stalls, campus kiosks, and pop-up vendors  
**Personas:** Marco (Waiting Customer) and Ate Gina (Stall Operator / Lead Cook)  
**GitHub Issue:** #5 (`Week 6: queries, reports and REST API`)

---

## 1a. Questions the Database Must Answer

| Question | Who asks | Requirement | Kind of query |
| --- | --- | --- | --- |
| Who is currently waiting or called, with their customer name, food category, and order type? | Staff (Ate Gina) | FR-05, FR-08 | Multi-table `JOIN` of three tables (`tickets`, `users`, `services`) |
| What number am I in line for my food category, out of how many waiting? | Waiting customer (Marco) | FR-02 | Window function (`ROW_NUMBER()` and `COUNT(*) OVER` partitioned by `service_id` in a CTE) |
| How many orders joined, were served, marked no-show, or cancelled each day over the past 7 days, and what percentage were served? | Staff (Ate Gina) | FR-13 | Aggregate with `COUNT(*) FILTER (WHERE ...)` and `GROUP BY` Philippine date inside a CTE |
| Which food categories had orders today (including categories with zero orders) and what was their average wait time? | Staff (Ate Gina) | FR-09, FR-13 | `LEFT JOIN` (`services` to `tickets` with date filter in `ON`), `GROUP BY`, and interval `AVG` |
| Which waiting customers have already waited longer than the historical average wait time? | Staff (Ate Gina) | FR-05 | Scalar subquery comparing `now() - created_at` against `AVG(called_at - created_at)` |
| **Persona Report:** Does packing Take-out orders take longer between calling and serving than plating Dine-in meals, and what is the volume split? | Staff (Ate Gina) | FR-08, FR-13 | Aggregate (`COUNT(*)`, `AVG(served_at - called_at)`) with `GROUP BY order_type` |

---

## 1b. REST API Endpoints (`/api/v1`)

All endpoints return JSON. Errors follow a uniform RFC 9457-inspired shape: `{"title": "...", "status": <code>, "errors": {...}}`.

| Method and path | Purpose | Success | Errors | Requirement |
| --- | --- | --- | --- | --- |
| `GET /api/v1/services` | List active food categories with prep times (or all categories when `?include_inactive=true`) | 200 | — | FR-01, FR-12 |
| `POST /api/v1/services` | Create a new food category on the stall menu *(setting resource)* | 201 | 400, 409, 422 | FR-12 |
| `PATCH /api/v1/services/{id}` | Update food category name, `avg_minutes`, or toggle `active` *(setting resource)* | 200 | 400, 404, 409, 422 | FR-12 |
| `GET /api/v1/tickets` | List tickets filtered by `status` and optional `service_id`, paginated (`limit`, `offset`) | 200 | 400 | FR-05 |
| `POST /api/v1/tickets` | Join the order queue (`name`, `email`, `service_id`, `order_type`) | 201 | 400, 422 | FR-01, FR-08, FR-10 |
| `GET /api/v1/tickets/{id}` | Read one ticket with its live `position` and `in_line` count | 200 | 404 | FR-02 |
| `PATCH /api/v1/tickets/{id}` | Transition ticket status (`called`, `served`, `no-show`, `cancelled`, `waiting`) via state machine | 200 | 400, 404, 409, 422 | FR-03, FR-06, FR-07 |
| `DELETE /api/v1/tickets/{id}` | Permanently remove an erroneous or test ticket | 204 | 404 | FR-14 |
| `POST /api/v1/services/{id}/call-next` | Concurrency-safely call the oldest waiting ticket for a food category (`FOR UPDATE SKIP LOCKED`) | 200 | 404, 409 | FR-06, NFR-02 |