"""REST API v1 Blueprint for angOrderQ (/api/v1)."""
from flask import Blueprint, current_app, request, url_for
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from werkzeug.exceptions import HTTPException

from models import Service, Ticket, User, db
from queries import call_next, queue_position

api = Blueprint("api", __name__, url_prefix="/api/v1")

STATUSES = {"waiting", "called", "served", "no-show", "cancelled"}
ORDER_TYPES = {"Dine-in", "Take-out"}

# Allowed status transitions (State Machine)
NEXT = {
    "waiting": {"called", "cancelled"},
    "called": {"served", "no-show", "waiting"},
}


def problem(status, title, errors=None):
    """Return a uniform JSON error response: {"title": ..., "status": ..., "errors": {...}}."""
    body = {"title": title, "status": status}
    if errors:
        body["errors"] = errors
    return body, status


@api.errorhandler(HTTPException)
def http_error(e):
    return problem(e.code, e.name)


@api.app_errorhandler(404)
@api.app_errorhandler(405)
def routing_error(e):
    # Catch bad URLs or HTTP methods under /api/v1 as JSON; keep HTML pages untouched.
    if request.path.startswith(api.url_prefix):
        return problem(e.code, e.name)
    return e


@api.errorhandler(Exception)
def server_error(e):
    db.session.rollback()
    current_app.logger.exception(e)
    return problem(500, "Something went wrong.")


def service_json(s):
    """Serialize a food category (Service) to a dictionary."""
    return {
        "id": s.id,
        "name": s.name,
        "avg_minutes": s.avg_minutes,
        "active": s.active,
    }


def ticket_json(t):
    """Serialize a Ticket with its live window-function queue position."""
    position, in_line = queue_position(t.id)
    return {
        "id": t.id,
        "number": t.number,
        "customer": t.user.name,
        "order_type": t.order_type,
        "status": t.status,
        "service_id": t.service_id,
        "service": t.service.name,
        "position": position,
        "in_line": in_line,
        "created_at": t.created_at.isoformat(),
        "called_at": t.called_at.isoformat() if t.called_at else None,
        "served_at": t.served_at.isoformat() if t.served_at else None,
    }


# ---------------------------------------------------------------------------
# Food Categories (Setting Resource: /api/v1/services)
# ---------------------------------------------------------------------------

@api.get("/services")
def list_services():
    include_inactive = request.args.get("include_inactive", "").lower() == "true"
    stmt = db.select(Service)
    if not include_inactive:
        stmt = stmt.filter_by(active=True)
    stmt = stmt.order_by(Service.name)
    return [service_json(s) for s in db.session.scalars(stmt)]


@api.post("/services")
def create_service():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return problem(400, "Body must be a JSON object.")

    errors = {}
    name = data.get("name")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 60:
        errors["name"] = "Required string up to 60 characters."

    avg_minutes = data.get("avg_minutes", 10)
    if not isinstance(avg_minutes, int) or isinstance(avg_minutes, bool) or avg_minutes <= 0:
        errors["avg_minutes"] = "Must be a positive integer greater than 0."

    active = data.get("active", True)
    if not isinstance(active, bool):
        errors["active"] = "Must be true or false."

    if errors:
        return problem(422, "Invalid food category.", errors)

    clean_name = name.strip()
    existing = db.session.scalar(db.select(Service).filter_by(name=clean_name))
    if existing is not None:
        return problem(409, f"Food category '{clean_name}' already exists.")

    s = Service(name=clean_name, avg_minutes=avg_minutes, active=active)
    db.session.add(s)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return problem(409, f"Food category '{clean_name}' already exists.")

    return service_json(s), 201, {"Location": f"{api.url_prefix}/services"}


@api.patch("/services/<int:service_id>")
def update_service(service_id):
    s = db.get_or_404(Service, service_id)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return problem(400, "Body must be a JSON object.")

    if not any(k in data for k in ("name", "avg_minutes", "active")):
        return problem(
            422,
            "Invalid change.",
            {"body": "Provide at least one of: name, avg_minutes, active."},
        )

    errors = {}
    if "name" in data:
        name = data["name"]
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 60:
            errors["name"] = "Required string up to 60 characters."

    if "avg_minutes" in data:
        mins = data["avg_minutes"]
        if not isinstance(mins, int) or isinstance(mins, bool) or mins <= 0:
            errors["avg_minutes"] = "Must be a positive integer greater than 0."

    if "active" in data and not isinstance(data["active"], bool):
        errors["active"] = "Must be true or false."

    if errors:
        return problem(422, "Invalid food category update.", errors)

    if "name" in data:
        clean_name = data["name"].strip()
        clash = db.session.scalar(
            db.select(Service).where(Service.name == clean_name, Service.id != s.id)
        )
        if clash is not None:
            return problem(409, f"Food category '{clean_name}' already exists.")
        s.name = clean_name

    if "avg_minutes" in data:
        s.avg_minutes = data["avg_minutes"]
    if "active" in data:
        s.active = data["active"]

    db.session.commit()
    return service_json(s)


@api.post("/services/<int:service_id>/call-next")
def api_call_next(service_id):
    db.get_or_404(Service, service_id)
    t = call_next(service_id)
    if t is None:
        return problem(409, "No one is waiting for this food category.")
    return ticket_json(t)


# ---------------------------------------------------------------------------
# Tickets (/api/v1/tickets)
# ---------------------------------------------------------------------------

def validate_ticket(data):
    errors = {}
    name = data.get("name")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
        errors["name"] = "Required, up to 80 characters."

    email = data.get("email")
    if (
        not isinstance(email, str)
        or "@" not in email
        or "." not in email
        or len(email.strip()) > 120
    ):
        errors["email"] = "Enter a valid email address."

    sid = data.get("service_id")
    if not isinstance(sid, int) or isinstance(sid, bool):
        errors["service_id"] = "Required integer."
    else:
        s = db.session.get(Service, sid)
        if s is None or not s.active:
            errors["service_id"] = "No such active food category."

    order_type = data.get("order_type", "Dine-in")
    if not isinstance(order_type, str) or order_type not in ORDER_TYPES:
        errors["order_type"] = "Must be 'Dine-in' or 'Take-out'."

    return errors


@api.get("/tickets")
def list_tickets():
    status = request.args.get("status", "waiting")
    if status not in STATUSES:
        return problem(400, f"Unknown status '{status}'.")

    limit = min(max(request.args.get("limit", 20, type=int), 1), 100)
    offset = max(request.args.get("offset", 0, type=int), 0)

    base = db.select(Ticket).filter_by(status=status)
    service_id = request.args.get("service_id", type=int)
    if service_id:
        base = base.filter_by(service_id=service_id)

    total = db.session.scalar(db.select(func.count()).select_from(base.subquery()))
    items = db.session.scalars(
        base.order_by(Ticket.created_at, Ticket.id).limit(limit).offset(offset)
    ).all()

    return {
        "items": [ticket_json(t) for t in items],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@api.post("/tickets")
def create_ticket():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return problem(400, "Body must be a JSON object.")

    errors = validate_ticket(data)
    if errors:
        return problem(422, "Invalid ticket.", errors)

    email = data["email"].strip().lower()
    clean_name = data["name"].strip()
    user = db.session.scalar(db.select(User).filter_by(email=email))
    if user is None:
        user = User(name=clean_name, email=email, role="customer")
        db.session.add(user)
    else:
        user.name = clean_name

    max_num = db.session.scalar(db.select(func.max(Ticket.number)))
    next_num = (max_num + 1) if max_num else 101

    t = Ticket(
        number=next_num,
        user=user,
        service_id=data["service_id"],
        order_type=data.get("order_type", "Dine-in"),
        status="waiting",
    )
    db.session.add(t)
    db.session.commit()
    return ticket_json(t), 201, {"Location": url_for("api.get_ticket", ticket_id=t.id)}


@api.get("/tickets/<int:ticket_id>")
def get_ticket(ticket_id):
    return ticket_json(db.get_or_404(Ticket, ticket_id))


@api.patch("/tickets/<int:ticket_id>")
def update_ticket(ticket_id):
    t = db.get_or_404(Ticket, ticket_id)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return problem(400, "Body must be a JSON object.")
    if "status" not in data:
        return problem(422, "Invalid change.", {"status": "Required."})

    new = data["status"]
    if new not in STATUSES:
        return problem(
            422, "Invalid change.", {"status": f"Must be one of {sorted(STATUSES)}."}
        )
    if new not in NEXT.get(t.status, set()):
        return problem(409, f"Cannot go from {t.status} to {new}.")

    t.status = new
    if new == "called":
        t.called_at = func.now()
    elif new == "served":
        if t.called_at is None:
            t.called_at = func.now()
        t.served_at = func.now()

    db.session.commit()
    return ticket_json(t)


@api.delete("/tickets/<int:ticket_id>")
def delete_ticket(ticket_id):
    db.session.delete(db.get_or_404(Ticket, ticket_id))
    db.session.commit()
    return "", 204