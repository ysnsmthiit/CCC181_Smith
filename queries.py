"""SQL queries for angOrderQ, written with sqlalchemy.text() and bound parameters."""
from sqlalchemy import text

from models import db

WAITING_LIST = text("""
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


def waiting_list(service_id=None):
    """Fetch active queue rows with customer and category names in one JOIN query."""
    return db.session.execute(WAITING_LIST, {"service_id": service_id}).mappings().all()


def service_counts():
    """Fetch all food categories with their active waiting/called counts in one query."""
    return db.session.execute(SERVICE_COUNTS).mappings().all()