"""SQL queries for angOrderQ, written with sqlalchemy.text() and bound parameters."""
from sqlalchemy import text

from models import Ticket, db

WAITING_LIST = text("""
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
    ORDER BY t.created_at, t.id
""")

SERVICE_COUNTS = text("""
    SELECT s.id,
           s.name,
           COUNT(t.id) AS active_count
    FROM services s
    LEFT JOIN tickets t
           ON t.service_id = s.id
          AND t.status IN ('waiting', 'called')
    GROUP BY s.id, s.name
    ORDER BY s.name
""")

POSITION = text("""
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
    SELECT position, in_line FROM line WHERE id = :ticket_id
""")

DAILY_SUMMARY = text("""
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
    LIMIT 7
""")

SERVICES_TODAY = text("""
    SELECT s.name,
           COUNT(t.id)                     AS tickets,
           AVG(t.called_at - t.created_at) AS avg_wait
    FROM services s
    LEFT JOIN tickets t
           ON t.service_id = s.id
          AND (t.created_at AT TIME ZONE 'Asia/Manila')::date
              = (now() AT TIME ZONE 'Asia/Manila')::date
    GROUP BY s.name
    ORDER BY tickets DESC, s.name
""")

ORDER_TYPE_TURNAROUND = text("""
    SELECT order_type,
           COUNT(*)                   AS total_orders,
           AVG(served_at - called_at) AS avg_prep_time
    FROM tickets
    WHERE served_at IS NOT NULL
    GROUP BY order_type
    ORDER BY order_type
""")


def waiting_list(service_id=None):
    """Fetch active queue rows with customer, category, and long-wait flag."""
    return db.session.execute(WAITING_LIST, {"service_id": service_id}).mappings().all()


def service_counts():
    """Fetch all food categories with their active waiting/called counts."""
    return db.session.execute(SERVICE_COUNTS).mappings().all()


def queue_position(ticket_id):
    """Return (position, in_line) for a waiting ticket, or (None, None) if not waiting."""
    row = db.session.execute(POSITION, {"ticket_id": ticket_id}).first()
    return (row.position, row.in_line) if row else (None, None)


def daily_summary():
    """Return 7-day ticket totals and served percentage in Philippine Time."""
    return db.session.execute(DAILY_SUMMARY).mappings().all()


def services_today():
    """Return today's order count and average wait interval per food category."""
    return db.session.execute(SERVICES_TODAY).mappings().all()


def order_type_turnaround():
    """Return completed order counts and avg prep time (served_at - called_at) by Dine-in vs Take-out."""
    return db.session.execute(ORDER_TYPE_TURNAROUND).mappings().all()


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