# angOrderQ REST API Reference (`v1`)

Base URL (local development): `http://127.0.0.1:5000/api/v1`

All responses have `Content-Type: application/json` (except `204 No Content`). Every error response shares a uniform JSON structure:

```json
{
  "status": 422,
  "title": "Invalid ticket.",
  "errors": {
    "email": "Enter a valid email address."
  }
}
```

---

## Endpoint Summary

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

---

## Food Categories (`/api/v1/services`)

### `GET /api/v1/services`
List food categories ordered alphabetically by name.

- **Query Parameters:** `include_inactive` (optional boolean, default `false` — pass `true` to include deactivated categories).

**200 OK**
```json
[
  { "active": true, "avg_minutes": 5, "id": 2, "name": "Drinks & Beverages" },
  { "active": true, "avg_minutes": 10, "id": 1, "name": "Meals & Combos" },
  { "active": true, "avg_minutes": 5, "id": 3, "name": "Snacks & Sides" }
]
```

**405 Method Not Allowed** *(e.g. `DELETE /api/v1/services`)*
```json
{ "status": 405, "title": "Method Not Allowed" }
```

---

### `POST /api/v1/services`
Add a new food category to Ate Gina's stall menu.

- **Request Body:** `name` (required string, 1–60 chars), `avg_minutes` (optional positive integer, default `10`), `active` (optional boolean, default `true`).

```json
{ "name": "Grilled Skewers", "avg_minutes": 8, "active": true }
```

**201 Created** · `Location: /api/v1/services`
```json
{ "active": true, "avg_minutes": 8, "id": 4, "name": "Grilled Skewers" }
```

**422 Unprocessable Content**
```json
{
  "errors": {
    "avg_minutes": "Must be a positive integer greater than 0.",
    "name": "Required string up to 60 characters."
  },
  "status": 422,
  "title": "Invalid food category."
}
```

---

### `PATCH /api/v1/services/{id}`
Update prep time, rename a food category, or toggle menu availability (`active`).

- **Path Parameters:** `id` (integer category ID).
- **Request Body:** At least one of `name`, `avg_minutes`, or `active`.

```json
{ "avg_minutes": 12, "active": false }
```

**200 OK**
```json
{ "active": false, "avg_minutes": 12, "id": 4, "name": "Grilled Skewers" }
```

**404 Not Found**
```json
{ "status": 404, "title": "Not Found" }
```

---

### `POST /api/v1/services/{id}/call-next`
Atomically lock and call the oldest `waiting` ticket for the specified food category (`FOR UPDATE SKIP LOCKED`).

- **Path Parameters:** `id` (integer category ID).

**200 OK**
```json
{
  "called_at": "2026-12-02T00:30:15.412000+00:00",
  "created_at": "2026-12-02T00:28:10.105000+00:00",
  "customer": "Marco Reyes",
  "id": 1,
  "in_line": null,
  "number": 101,
  "order_type": "Take-out",
  "position": null,
  "served_at": null,
  "service": "Meals & Combos",
  "service_id": 1,
  "status": "called"
}
```

**409 Conflict** *(no tickets currently waiting in that category)*
```json
{ "status": 409, "title": "No one is waiting for this food category." }
```

---

## Tickets (`/api/v1/tickets`)

### `GET /api/v1/tickets`
List tickets in deterministic FIFO order (`created_at, id`) with pagination.

- **Query Parameters:**
  - `status` (optional, default `waiting` — one of `waiting`, `called`, `served`, `no-show`, `cancelled`)
  - `service_id` (optional integer filter)
  - `limit` (optional integer, default `20`, max `100`)
  - `offset` (optional integer, default `0`)

**200 OK**
```json
{
  "items": [
    {
      "called_at": null,
      "created_at": "2026-12-02T00:28:10.105000+00:00",
      "customer": "Marco Reyes",
      "id": 1,
      "in_line": 2,
      "number": 101,
      "order_type": "Take-out",
      "position": 1,
      "served_at": null,
      "service": "Meals & Combos",
      "service_id": 1,
      "status": "waiting"
    }
  ],
  "limit": 20,
  "offset": 0,
  "total": 1
}
```

**400 Bad Request**
```json
{ "status": 400, "title": "Unknown status 'invalid'." }
```

---

### `POST /api/v1/tickets`
Join the order queue. Finds or creates a `User` profile by email (`FR-10`).

- **Request Body:**
  - `name` (required string, 1–80 chars)
  - `email` (required valid email, max 120 chars)
  - `service_id` (required integer referencing an active food category)
  - `order_type` (optional string, `"Dine-in"` or `"Take-out"`, default `"Dine-in"`)

```json
{
  "name": "Marco Reyes",
  "email": "marco.api@campus.edu",
  "service_id": 1,
  "order_type": "Take-out"
}
```

**201 Created** · `Location: /api/v1/tickets/1`
```json
{
  "called_at": null,
  "created_at": "2026-12-02T00:28:10.105000+00:00",
  "customer": "Marco Reyes",
  "id": 1,
  "in_line": 1,
  "number": 101,
  "order_type": "Take-out",
  "position": 1,
  "served_at": null,
  "service": "Meals & Combos",
  "service_id": 1,
  "status": "waiting"
}
```

**422 Unprocessable Content**
```json
{
  "errors": {
    "email": "Enter a valid email address.",
    "name": "Required, up to 80 characters.",
    "order_type": "Must be 'Dine-in' or 'Take-out'.",
    "service_id": "No such active food category."
  },
  "status": 422,
  "title": "Invalid ticket."
}
```

---

### `GET /api/v1/tickets/{id}`
Fetch a single ticket with its live window-function `position` and `in_line` count.

- **Path Parameters:** `id` (integer ticket ID).

**200 OK**
```json
{
  "called_at": null,
  "created_at": "2026-12-02T00:28:15.220000+00:00",
  "customer": "Ana Lim",
  "id": 2,
  "in_line": 2,
  "number": 102,
  "order_type": "Dine-in",
  "position": 2,
  "served_at": null,
  "service": "Meals & Combos",
  "service_id": 1,
  "status": "waiting"
}
```

**404 Not Found**
```json
{ "status": 404, "title": "Not Found" }
```

---

### `PATCH /api/v1/tickets/{id}`
Transition a ticket's status according to the server state machine:
- `waiting` -> `called`, `cancelled`
- `called` -> `served`, `no-show`, `waiting`

- **Path Parameters:** `id` (integer ticket ID).
- **Request Body:** `{ "status": "<target_status>" }`

```json
{ "status": "served" }
```

**200 OK**
```json
{
  "called_at": "2026-12-02T00:30:15.412000+00:00",
  "created_at": "2026-12-02T00:28:10.105000+00:00",
  "customer": "Marco Reyes",
  "id": 1,
  "in_line": null,
  "number": 101,
  "order_type": "Take-out",
  "position": null,
  "served_at": "2026-12-02T00:32:04.881000+00:00",
  "service": "Meals & Combos",
  "service_id": 1,
  "status": "served"
}
```

**409 Conflict** *(disallowed state transition, e.g. `waiting` directly to `served`)*
```json
{ "status": 409, "title": "Cannot go from waiting to served." }
```

---

### `DELETE /api/v1/tickets/{id}`
Permanently delete a mistaken or test ticket record.

- **Path Parameters:** `id` (integer ticket ID).

**204 No Content** *(empty body)*

**404 Not Found** *(if already deleted or nonexistent)*
```json
{ "status": 404, "title": "Not Found" }
```