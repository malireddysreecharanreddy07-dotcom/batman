"""
Sport Sphere - Cloud-Based Sports Event Management and Ticketing Platform
Single-file Flask backend with Amazon DynamoDB, Amazon SNS, and local demo mode.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError
from flask import Flask, jsonify, render_template, request

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# ---------------------------------------------------------------------------
# Configuration (non-secret environment variables only)
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
DEMO_DATA_PATH = INSTANCE_DIR / "demo_data.json"

AWS_REGION = os.getenv("AWS_REGION", "us-east-1")
DYNAMODB_EVENTS_TABLE = os.getenv("DYNAMODB_EVENTS_TABLE", "SportSphere_Events")
DYNAMODB_BOOKINGS_TABLE = os.getenv("DYNAMODB_BOOKINGS_TABLE", "SportSphere_Bookings")
DYNAMODB_NOTIFICATIONS_TABLE = os.getenv("DYNAMODB_NOTIFICATIONS_TABLE", "SportSphere_Notifications")
SNS_TOPIC_ARN = os.getenv("SNS_TOPIC_ARN", "").strip()

# Mode: "auto" (default), "aws", or "demo"
SPORT_SPHERE_MODE = os.getenv("SPORT_SPHERE_MODE", "auto").strip().lower()

SPORT_META = {
    "Football": {"icon": "⚽", "accent": "#10b981"},
    "Basketball": {"icon": "🏀", "accent": "#f97316"},
    "Cricket": {"icon": "🏏", "accent": "#06b6d4"},
    "Tennis": {"icon": "🎾", "accent": "#eab308"},
    "Esports": {"icon": "🎮", "accent": "#8b5cf6"},
    "Athletics": {"icon": "🏃", "accent": "#ec4899"},
    "Baseball": {"icon": "⚾", "accent": "#ef4444"},
    "Rugby": {"icon": "🏉", "accent": "#14b8a6"},
    "Other": {"icon": "🏆", "accent": "#38bdf8"},
}

app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def decimal_to_native(obj: Any) -> Any:
    """Convert DynamoDB Decimal objects to int/float for JSON serialization."""
    if isinstance(obj, list):
        return [decimal_to_native(item) for item in obj]
    if isinstance(obj, dict):
        return {k: decimal_to_native(v) for k, v in obj.items()}
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    return obj


def native_to_decimal(obj: Any) -> Any:
    """Convert float/int numbers into Decimal for DynamoDB writes."""
    if isinstance(obj, list):
        return [native_to_decimal(item) for item in obj]
    if isinstance(obj, dict):
        return {k: native_to_decimal(v) for k, v in obj.items()}
    if isinstance(obj, float):
        return Decimal(str(obj))
    return obj


# ---------------------------------------------------------------------------
# AWS / Local Demo Mode Initialization
# ---------------------------------------------------------------------------
def init_aws_clients():
    """Attempt to initialize Boto3 DynamoDB & SNS clients via default credential chain."""
    if SPORT_SPHERE_MODE == "demo":
        return None, None, "demo", "Explicitly configured for local demo mode."

    try:
        session = boto3.Session(region_name=AWS_REGION)
        credentials = session.get_credentials()
        if credentials is None:
            if SPORT_SPHERE_MODE == "aws":
                return None, None, "demo", "AWS mode requested, but no IAM credentials found. Falling back to demo mode."
            return None, None, "demo", "No AWS credentials detected; running in local demo mode."

        dynamodb = session.resource("dynamodb")
        events_table = dynamodb.Table(DYNAMODB_EVENTS_TABLE)
        # Lightweight check to confirm table access
        events_table.load()
        sns_client = session.client("sns")
        return dynamodb, sns_client, "aws", f"Connected to DynamoDB ({AWS_REGION})."
    except (NoCredentialsError, ClientError, BotoCoreError, Exception) as exc:
        reason = f"AWS unavailable ({type(exc).__name__}); running in local demo mode."
        return None, None, "demo", reason


DYNAMODB_RESOURCE, SNS_CLIENT, ACTIVE_MODE, MODE_REASON = init_aws_clients()


def is_aws_mode() -> bool:
    return ACTIVE_MODE == "aws" and DYNAMODB_RESOURCE is not None


# ---------------------------------------------------------------------------
# Local JSON Persistence (Demo Mode)
# ---------------------------------------------------------------------------
def ensure_demo_file() -> None:
    INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
    if not DEMO_DATA_PATH.exists():
        DEMO_DATA_PATH.write_text(
            json.dumps({"events": [], "bookings": [], "notifications": []}, indent=2),
            encoding="utf-8",
        )


def load_demo_data() -> dict[str, list[dict[str, Any]]]:
    ensure_demo_file()
    try:
        data = json.loads(DEMO_DATA_PATH.read_text(encoding="utf-8"))
        data.setdefault("events", [])
        data.setdefault("bookings", [])
        data.setdefault("notifications", [])
        return data
    except (json.JSONDecodeError, OSError):
        return {"events": [], "bookings": [], "notifications": []}


def save_demo_data(data: dict[str, list[dict[str, Any]]]) -> None:
    ensure_demo_file()
    DEMO_DATA_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# Notification Helper (Amazon SNS + Local Simulation)
# ---------------------------------------------------------------------------
def send_notification(notif_type: str, subject: str, message: str, recipient: str = "all@sportsphere.local") -> dict[str, Any]:
    notif_id = f"NTF-{uuid.uuid4().hex[:8].upper()}"
    record: dict[str, Any] = {
        "notification_id": notif_id,
        "type": notif_type,
        "subject": subject,
        "message": message,
        "recipient": recipient,
        "channel": "SIMULATED_SNS",
        "created_at": utc_now_iso(),
    }

    if is_aws_mode() and SNS_CLIENT is not None and SNS_TOPIC_ARN:
        try:
            SNS_CLIENT.publish(
                TopicArn=SNS_TOPIC_ARN,
                Subject=subject[:100],
                Message=message,
                MessageAttributes={
                    "event_type": {"DataType": "String", "StringValue": notif_type},
                    "recipient": {"DataType": "String", "StringValue": recipient},
                },
            )
            record["channel"] = "AWS_SNS"
        except (ClientError, BotoCoreError) as exc:
            record["channel"] = "SNS_FAILED_SIMULATED"
            record["error"] = str(exc)

    if is_aws_mode():
        try:
            table = DYNAMODB_RESOURCE.Table(DYNAMODB_NOTIFICATIONS_TABLE)
            table.put_item(Item=native_to_decimal(record))
        except (ClientError, BotoCoreError):
            pass
    else:
        data = load_demo_data()
        data["notifications"].insert(0, record)
        save_demo_data(data)

    return record


# ---------------------------------------------------------------------------
# Repository Helpers (DynamoDB or Local JSON)
# ---------------------------------------------------------------------------
def repo_list_events() -> list[dict[str, Any]]:
    if is_aws_mode():
        table = DYNAMODB_RESOURCE.Table(DYNAMODB_EVENTS_TABLE)
        resp = table.scan()
        items = decimal_to_native(resp.get("Items", []))
    else:
        items = load_demo_data()["events"]
    return sorted(items, key=lambda e: e.get("date", "9999-99-99"))


def repo_get_event(event_id: str) -> dict[str, Any] | None:
    if is_aws_mode():
        table = DYNAMODB_RESOURCE.Table(DYNAMODB_EVENTS_TABLE)
        resp = table.get_item(Key={"event_id": event_id})
        item = resp.get("Item")
        return decimal_to_native(item) if item else None
    for event in load_demo_data()["events"]:
        if event.get("event_id") == event_id:
            return event
    return None


def repo_save_event(event: dict[str, Any]) -> None:
    if is_aws_mode():
        table = DYNAMODB_RESOURCE.Table(DYNAMODB_EVENTS_TABLE)
        table.put_item(Item=native_to_decimal(event))
        return
    data = load_demo_data()
    for idx, existing in enumerate(data["events"]):
        if existing.get("event_id") == event["event_id"]:
            data["events"][idx] = event
            save_demo_data(data)
            return
    data["events"].append(event)
    save_demo_data(data)


def repo_delete_event(event_id: str) -> bool:
    if is_aws_mode():
        table = DYNAMODB_RESOURCE.Table(DYNAMODB_EVENTS_TABLE)
        table.delete_item(Key={"event_id": event_id})
        return True
    data = load_demo_data()
    before = len(data["events"])
    data["events"] = [e for e in data["events"] if e.get("event_id") != event_id]
    if len(data["events"]) < before:
        save_demo_data(data)
        return True
    return False


def repo_list_bookings() -> list[dict[str, Any]]:
    if is_aws_mode():
        table = DYNAMODB_RESOURCE.Table(DYNAMODB_BOOKINGS_TABLE)
        resp = table.scan()
        items = decimal_to_native(resp.get("Items", []))
    else:
        items = load_demo_data()["bookings"]
    return sorted(items, key=lambda b: b.get("created_at", ""), reverse=True)


def repo_get_booking(booking_id: str) -> dict[str, Any] | None:
    if is_aws_mode():
        table = DYNAMODB_RESOURCE.Table(DYNAMODB_BOOKINGS_TABLE)
        resp = table.get_item(Key={"booking_id": booking_id})
        item = resp.get("Item")
        return decimal_to_native(item) if item else None
    for booking in load_demo_data()["bookings"]:
        if booking.get("booking_id") == booking_id:
            return booking
    return None


def repo_save_booking(booking: dict[str, Any]) -> None:
    if is_aws_mode():
        table = DYNAMODB_RESOURCE.Table(DYNAMODB_BOOKINGS_TABLE)
        table.put_item(Item=native_to_decimal(booking))
        return
    data = load_demo_data()
    for idx, existing in enumerate(data["bookings"]):
        if existing.get("booking_id") == booking["booking_id"]:
            data["bookings"][idx] = booking
            save_demo_data(data)
            return
    data["bookings"].insert(0, booking)
    save_demo_data(data)


def repo_list_notifications() -> list[dict[str, Any]]:
    if is_aws_mode():
        table = DYNAMODB_RESOURCE.Table(DYNAMODB_NOTIFICATIONS_TABLE)
        resp = table.scan()
        items = decimal_to_native(resp.get("Items", []))
    else:
        items = load_demo_data()["notifications"]
    return sorted(items, key=lambda n: n.get("created_at", ""), reverse=True)


# ---------------------------------------------------------------------------
# Validation Helpers
# ---------------------------------------------------------------------------
def build_tiers_from_payload(payload: dict[str, Any], existing_tiers: dict[str, Any] | None = None) -> dict[str, dict[str, int]]:
    tiers: dict[str, dict[str, int]] = {}
    defaults = {
        "VIP": (180, 50),
        "Grandstand": (95, 150),
        "General": (40, 300),
    }
    raw_tiers = payload.get("tiers") if isinstance(payload.get("tiers"), dict) else {}

    for tier_name, (default_price, default_cap) in defaults.items():
        tier_in = raw_tiers.get(tier_name) if isinstance(raw_tiers.get(tier_name), dict) else {}
        price = int(float(tier_in.get("price", payload.get(f"{tier_name.lower()}_price", default_price))))
        capacity = int(tier_in.get("capacity", payload.get(f"{tier_name.lower()}_capacity", default_cap)))
        if price < 0 or capacity < 0:
            raise ValueError(f"{tier_name} price and capacity must be non-negative.")

        if existing_tiers and tier_name in existing_tiers:
            old_cap = int(existing_tiers[tier_name].get("capacity", capacity))
            old_avail = int(existing_tiers[tier_name].get("available", old_cap))
            sold = max(0, old_cap - old_avail)
            available = max(0, capacity - sold)
        else:
            available = int(tier_in.get("available", capacity))
        tiers[tier_name] = {"price": price, "capacity": capacity, "available": min(available, capacity)}

    return tiers


# ---------------------------------------------------------------------------
# HTML Page Routes
# ---------------------------------------------------------------------------
@app.route("/")
def index_page():
    return render_template("index.html", active_page="home", mode=ACTIVE_MODE)


@app.route("/events")
def events_page():
    return render_template("events.html", active_page="events", mode=ACTIVE_MODE)


@app.route("/events/<event_id>")
def event_detail_page(event_id: str):
    event = repo_get_event(event_id)
    if not event:
        return render_template("events.html", active_page="events", mode=ACTIVE_MODE, error_message="Event not found."), 404
    return render_template("event_detail.html", active_page="events", mode=ACTIVE_MODE, event_id=event_id)


@app.route("/bookings")
def bookings_page():
    return render_template("bookings.html", active_page="bookings", mode=ACTIVE_MODE)


@app.route("/organizer")
def organizer_page():
    return render_template("organizer.html", active_page="organizer", mode=ACTIVE_MODE)


# ---------------------------------------------------------------------------
# REST API Routes
# ---------------------------------------------------------------------------
@app.route("/api/health", methods=["GET"])
def api_health():
    return jsonify({
        "status": "ok",
        "app": "Sport Sphere",
        "mode": ACTIVE_MODE,
        "mode_reason": MODE_REASON,
        "aws_region": AWS_REGION,
        "tables": {
            "events": DYNAMODB_EVENTS_TABLE,
            "bookings": DYNAMODB_BOOKINGS_TABLE,
            "notifications": DYNAMODB_NOTIFICATIONS_TABLE,
        },
        "sns_configured": bool(SNS_TOPIC_ARN),
        "timestamp": utc_now_iso(),
    })


@app.route("/api/stats", methods=["GET"])
def api_stats():
    events = repo_list_events()
    bookings = repo_list_bookings()
    confirmed = [b for b in bookings if b.get("status") == "Confirmed"]
    total_revenue = sum(float(b.get("total_amount", 0)) for b in confirmed)
    tickets_sold = sum(int(b.get("quantity", 0)) for b in confirmed)
    seats_available = sum(
        int(tier.get("available", 0))
        for evt in events
        for tier in evt.get("tiers", {}).values()
    )
    sports = sorted({e.get("sport", "Other") for e in events})
    return jsonify({
        "total_events": len(events),
        "total_bookings": len(bookings),
        "confirmed_bookings": len(confirmed),
        "tickets_sold": tickets_sold,
        "total_revenue": round(total_revenue, 2),
        "seats_available": seats_available,
        "sports": sports,
        "mode": ACTIVE_MODE,
    })


@app.route("/api/events", methods=["GET"])
def api_list_events():
    sport = request.args.get("sport", "").strip()
    status = request.args.get("status", "").strip()
    q = request.args.get("q", "").strip().lower()

    events = repo_list_events()
    if sport and sport.lower() != "all":
        events = [e for e in events if e.get("sport", "").lower() == sport.lower()]
    if status and status.lower() != "all":
        events = [e for e in events if e.get("status", "").lower() == status.lower()]
    if q:
        events = [
            e for e in events
            if q in e.get("title", "").lower()
            or q in e.get("venue", "").lower()
            or q in e.get("city", "").lower()
            or q in e.get("sport", "").lower()
        ]
    return jsonify({"events": events, "count": len(events)})


@app.route("/api/events/<event_id>", methods=["GET"])
def api_get_event(event_id: str):
    event = repo_get_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404
    return jsonify({"event": event})


@app.route("/api/events", methods=["POST"])
def api_create_event():
    payload = request.get_json(silent=True) or {}
    required = ["title", "sport", "venue", "city", "date", "time"]
    missing = [f for f in required if not str(payload.get(f, "")).strip()]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400

    try:
        tiers = build_tiers_from_payload(payload)
    except (ValueError, TypeError) as exc:
        return jsonify({"error": str(exc)}), 400

    sport = str(payload["sport"]).strip()
    meta = SPORT_META.get(sport, SPORT_META["Other"])
    event_id = f"evt-{uuid.uuid4().hex[:10]}"

    event = {
        "event_id": event_id,
        "title": str(payload["title"]).strip(),
        "sport": sport,
        "venue": str(payload["venue"]).strip(),
        "city": str(payload["city"]).strip(),
        "date": str(payload["date"]).strip(),
        "time": str(payload["time"]).strip(),
        "organizer": str(payload.get("organizer", "Sport Sphere Events")).strip() or "Sport Sphere Events",
        "status": str(payload.get("status", "Scheduled")).strip() or "Scheduled",
        "description": str(payload.get("description", "Live sporting event managed on Sport Sphere.")).strip(),
        "tiers": tiers,
        "icon": meta["icon"],
        "accent": meta["accent"],
        "created_at": utc_now_iso(),
    }

    try:
        repo_save_event(event)
        notif = send_notification(
            notif_type="EVENT_CREATED",
            subject=f"New Event Live: {event['title']}",
            message=f"{event['title']} ({event['sport']}) at {event['venue']}, {event['city']} on {event['date']} {event['time']}.",
            recipient="subscribers@sportsphere.local",
        )
        return jsonify({"event": event, "notification": notif, "message": "Event created successfully."}), 201
    except (ClientError, BotoCoreError, OSError) as exc:
        return jsonify({"error": f"Failed to create event: {exc}"}), 500


@app.route("/api/events/<event_id>", methods=["PUT"])
def api_update_event(event_id: str):
    existing = repo_get_event(event_id)
    if not existing:
        return jsonify({"error": "Event not found."}), 404

    payload = request.get_json(silent=True) or {}
    for field in ["title", "sport", "venue", "city", "date", "time", "organizer", "status", "description"]:
        if field in payload and str(payload[field]).strip():
            existing[field] = str(payload[field]).strip()

    meta = SPORT_META.get(existing["sport"], SPORT_META["Other"])
    existing["icon"] = meta["icon"]
    existing["accent"] = meta["accent"]

    try:
        if "tiers" in payload or any(k.endswith("_price") or k.endswith("_capacity") for k in payload):
            existing["tiers"] = build_tiers_from_payload(payload, existing_tiers=existing.get("tiers"))
        repo_save_event(existing)
        notif = send_notification(
            notif_type="EVENT_UPDATED",
            subject=f"Event Updated: {existing['title']}",
            message=f"{existing['title']} details updated (status: {existing['status']}, date: {existing['date']}).",
            recipient="subscribers@sportsphere.local",
        )
        return jsonify({"event": existing, "notification": notif, "message": "Event updated successfully."})
    except (ValueError, TypeError) as exc:
        return jsonify({"error": str(exc)}), 400
    except (ClientError, BotoCoreError, OSError) as exc:
        return jsonify({"error": f"Failed to update event: {exc}"}), 500


@app.route("/api/events/<event_id>", methods=["DELETE"])
def api_delete_event(event_id: str):
    existing = repo_get_event(event_id)
    if not existing:
        return jsonify({"error": "Event not found."}), 404
    try:
        repo_delete_event(event_id)
        send_notification(
            notif_type="EVENT_DELETED",
            subject=f"Event Removed: {existing['title']}",
            message=f"Event {existing['title']} ({event_id}) was removed by the organizer.",
            recipient="organizers@sportsphere.local",
        )
        return jsonify({"message": "Event deleted successfully.", "event_id": event_id})
    except (ClientError, BotoCoreError, OSError) as exc:
        return jsonify({"error": f"Failed to delete event: {exc}"}), 500


@app.route("/api/bookings", methods=["GET"])
def api_list_bookings():
    email = request.args.get("email", "").strip().lower()
    booking_id = request.args.get("booking_id", "").strip().lower()
    bookings = repo_list_bookings()
    if email:
        bookings = [b for b in bookings if email in b.get("attendee_email", "").lower()]
    if booking_id:
        bookings = [b for b in bookings if booking_id in b.get("booking_id", "").lower()]
    return jsonify({"bookings": bookings, "count": len(bookings)})


@app.route("/api/bookings", methods=["POST"])
def api_create_booking():
    payload = request.get_json(silent=True) or {}
    required = ["event_id", "attendee_name", "attendee_email", "tier", "quantity"]
    missing = [f for f in required if not str(payload.get(f, "")).strip()]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400

    event = repo_get_event(str(payload["event_id"]).strip())
    if not event:
        return jsonify({"error": "Selected event was not found."}), 404
    if event.get("status") == "Cancelled":
        return jsonify({"error": "Cannot book tickets for a cancelled event."}), 400

    tier_name = str(payload["tier"]).strip()
    tiers = event.get("tiers", {})
    if tier_name not in tiers:
        return jsonify({"error": f"Invalid ticket tier: {tier_name}"}), 400

    try:
        quantity = int(payload["quantity"])
    except (ValueError, TypeError):
        return jsonify({"error": "Quantity must be a valid integer."}), 400

    if quantity < 1 or quantity > 10:
        return jsonify({"error": "You can book between 1 and 10 tickets per transaction."}), 400

    tier = tiers[tier_name]
    if int(tier.get("available", 0)) < quantity:
        return jsonify({"error": f"Only {tier.get('available', 0)} {tier_name} seats left."}), 409

    attendee_email = str(payload["attendee_email"]).strip()
    if "@" not in attendee_email or "." not in attendee_email:
        return jsonify({"error": "Please enter a valid email address."}), 400

    unit_price = float(tier["price"])
    total_amount = round(unit_price * quantity, 2)
    booking_id = f"BKG-{datetime.now(timezone.utc).year}-{uuid.uuid4().hex[:6].upper()}"

    # Decrement seat availability
    tier["available"] = int(tier["available"]) - quantity
    event["tiers"][tier_name] = tier

    booking = {
        "booking_id": booking_id,
        "event_id": event["event_id"],
        "event_title": event["title"],
        "sport": event["sport"],
        "venue": event["venue"],
        "event_date": event["date"],
        "event_time": event["time"],
        "attendee_name": str(payload["attendee_name"]).strip(),
        "attendee_email": attendee_email,
        "attendee_phone": str(payload.get("attendee_phone", "")).strip(),
        "tier": tier_name,
        "quantity": quantity,
        "unit_price": unit_price,
        "total_amount": total_amount,
        "status": "Confirmed",
        "created_at": utc_now_iso(),
    }

    try:
        repo_save_event(event)
        repo_save_booking(booking)
        notif = send_notification(
            notif_type="BOOKING_CONFIRMED",
            subject=f"Ticket Confirmed: {event['title']}",
            message=f"Booking {booking_id} confirmed for {booking['attendee_name']} ({quantity} x {tier_name}, ${total_amount}).",
            recipient=attendee_email,
        )
        return jsonify({
            "booking": booking,
            "notification": notif,
            "message": f"Tickets booked! Confirmation ID: {booking_id}",
        }), 201
    except (ClientError, BotoCoreError, OSError) as exc:
        return jsonify({"error": f"Failed to complete booking: {exc}"}), 500


@app.route("/api/bookings/<booking_id>/cancel", methods=["POST"])
def api_cancel_booking(booking_id: str):
    booking = repo_get_booking(booking_id)
    if not booking:
        return jsonify({"error": "Booking not found."}), 404
    if booking.get("status") == "Cancelled":
        return jsonify({"error": "Booking is already cancelled."}), 400

    booking["status"] = "Cancelled"
    booking["cancelled_at"] = utc_now_iso()

    event = repo_get_event(booking["event_id"])
    if event and booking["tier"] in event.get("tiers", {}):
        tier = event["tiers"][booking["tier"]]
        tier["available"] = min(int(tier["capacity"]), int(tier["available"]) + int(booking["quantity"]))
        repo_save_event(event)

    try:
        repo_save_booking(booking)
        notif = send_notification(
            notif_type="BOOKING_CANCELLED",
            subject=f"Ticket Cancelled: {booking['event_title']}",
            message=f"Booking {booking_id} for {booking['attendee_name']} ({booking['quantity']} x {booking['tier']}) has been cancelled and seats released.",
            recipient=booking.get("attendee_email", "customer@sportsphere.local"),
        )
        return jsonify({
            "booking": booking,
            "notification": notif,
            "message": f"Booking {booking_id} cancelled and seats restored.",
        })
    except (ClientError, BotoCoreError, OSError) as exc:
        return jsonify({"error": f"Failed to cancel booking: {exc}"}), 500


@app.route("/api/notifications", methods=["GET"])
def api_list_notifications():
    notifications = repo_list_notifications()
    return jsonify({"notifications": notifications, "count": len(notifications)})


@app.errorhandler(404)
def handle_404(_err):
    if request.path.startswith("/api/"):
        return jsonify({"error": "API endpoint not found."}), 404
    return render_template("index.html", active_page="home", mode=ACTIVE_MODE), 404


@app.errorhandler(500)
def handle_500(_err):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Internal server error."}), 500
    return "Internal server error", 500


if __name__ == "__main__":
    ensure_demo_file()
    port = int(os.getenv("PORT", "5000"))
    host = os.getenv("HOST", "127.0.0.1")
    print(f"[Sport Sphere] Mode: {ACTIVE_MODE.upper()} | {MODE_REASON}")
    app.run(host=host, port=port, debug=os.getenv("FLASK_DEBUG", "false").lower() == "true")
