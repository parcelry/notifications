import copy
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from notifications.core import CoreUnavailable
from notifications.mailer import MailError
from notifications.webhooks import WebhookError

CUSTOMER_ID = "7d0c7b0e-5f0b-4a35-9d57-0c1b1a6f0001"
OTHER_CUSTOMER_ID = "7d0c7b0e-5f0b-4a35-9d57-0c1b1a6f0002"
ORDER_ID = "3f2a1c9e-1111-4c4c-8a8a-000000000001"


class FakeEvent:
    def __init__(self, type, data, id=None, occurred_at="2026-11-20T10:00:00Z"):
        self.id = id or str(uuid.uuid4())
        self.type = type
        self.data = data
        self.occurred_at = occurred_at
        self.raw = {}


def customer(customer_id=CUSTOMER_ID, email="ops@acme.example"):
    return {
        "id": customer_id,
        "name": "Acme Outdoor",
        "slug": "acme-outdoor",
        "contact_email": email,
        "status": "active",
        "shipping_prefs": {"preferred_carrier": None, "default_service_level": "standard"},
    }


def ship_to(email="jo@consignee.example"):
    return {
        "name": "Jo Consignee", "company": None, "line1": "1 Canal St", "line2": None,
        "city": "Amsterdam", "region": "NH", "postal_code": "1011AA", "country": "NL",
        "phone": None, "email": email,
    }


def order(order_id=ORDER_ID, email="jo@consignee.example"):
    return {
        "id": order_id,
        "order_number": "PO-000042",
        "customer_id": CUSTOMER_ID,
        "status": "fulfilling",
        "ship_to": ship_to(email),
    }


def order_confirmed(**overrides):
    data = {
        "order_id": ORDER_ID, "order_number": "PO-000042", "customer_id": CUSTOMER_ID,
        "reservation_id": str(uuid.uuid4()), "warehouse_code": "AMS1",
        "lines": [{"sku": "TENT-2P", "quantity": 2, "unit_price_cents": 12950}],
        "total_cents": 25900, "currency": "EUR", "ship_to": ship_to(),
        "service_level": "standard",
    }
    data.update(overrides)
    return FakeEvent("order.confirmed", data)


def shipment_shipped(**overrides):
    data = {
        "shipment_id": str(uuid.uuid4()), "order_id": ORDER_ID, "customer_id": CUSTOMER_ID,
        "carrier": "northwind", "service": "ground", "tracking_number": "NW123456",
        "tracking_url": "https://track.northwind.example/NW123456",
        "shipped_at": "2026-11-20T09:58:00Z",
    }
    data.update(overrides)
    return FakeEvent("shipment.shipped", data)


def stock_low(**overrides):
    data = {"customer_id": CUSTOMER_ID, "sku": "TENT-2P", "warehouse_code": "AMS1",
            "available": 3, "reorder_point": 5}
    data.update(overrides)
    return FakeEvent("stock.low", data)


class FakeCore:
    def __init__(self):
        self.customers = {CUSTOMER_ID: customer()}
        self.orders = {ORDER_ID: order()}
        self.down = False
        self.calls = []

    def get_customer(self, customer_id):
        self.calls.append(("customer", str(customer_id)))
        if self.down:
            raise CoreUnavailable("connection refused")
        return self.customers.get(str(customer_id))

    def get_order(self, order_id):
        self.calls.append(("order", str(order_id)))
        if self.down:
            raise CoreUnavailable("connection refused")
        return self.orders.get(str(order_id))


class FakeMailer:
    def __init__(self):
        self.sent = []
        self.fail = False

    def send(self, to, subject, body, headers=None):
        if self.fail:
            raise MailError("smtp down")
        self.sent.append({"to": to, "subject": subject, "body": body, "headers": headers or {}})


class FakeWebhookSender:
    def __init__(self, fail_times=0):
        self.fail_times = fail_times
        self.attempts = 0
        self.calls = []

    def send(self, url, secret, body, event_type, delivery_id):
        self.attempts += 1
        if self.attempts <= self.fail_times:
            raise WebhookError("receiver answered HTTP 500")
        self.calls.append({"url": url, "secret": secret, "body": body,
                           "event_type": event_type, "delivery_id": delivery_id})


class FakeStore:
    """In-memory stand-in for notifications.store.Store."""

    def __init__(self):
        self.preferences = {}
        self.subscriptions = []
        self.templates = {}
        self.processed = set()
        self.deliveries = {}

    @contextmanager
    def transaction(self):
        yield self

    def get_preferences(self, customer_id):
        return self.preferences.get(str(customer_id), {"email_enabled": True, "events": {}})

    def matching_subscriptions(self, customer_id, event_type):
        return [
            s for s in self.subscriptions
            if str(s["customer_id"]) == str(customer_id) and s.get("active", True)
            and ("*" in s["event_types"] or event_type in s["event_types"])
        ]

    def get_subscription(self, subscription_id):
        for s in self.subscriptions:
            if s["id"] == subscription_id:
                return s
        return None

    def get_template(self, event_type, channel="email"):
        return self.templates.get((event_type, channel))

    def create_delivery(self, event_id, event_type, customer_id, channel, recipient_key,
                        payload, recipient="", order_id=None, subscription_id=None):
        key = (event_id, channel, recipient_key)
        if key in self.processed:
            return None
        self.processed.add(key)
        delivery_id = uuid.uuid4()
        self.deliveries[delivery_id] = {
            "id": delivery_id, "customer_id": customer_id, "channel": channel,
            "event_type": event_type, "event_id": event_id, "order_id": order_id,
            "recipient": recipient, "recipient_key": recipient_key,
            "subscription_id": subscription_id, "payload": payload, "status": "pending",
            "attempts": 0, "last_error": None,
            "next_attempt_at": datetime.now(timezone.utc), "sent_at": None,
        }
        return delivery_id

    def claim(self, delivery_id):
        row = self.deliveries.get(delivery_id)
        if row is None or row["status"] not in ("pending", "failed"):
            return None
        return copy.deepcopy(row)

    def due(self, limit=50):
        now = datetime.now(timezone.utc)
        return [d["id"] for d in self.deliveries.values()
                if d["status"] in ("pending", "failed") and d["next_attempt_at"] <= now][:limit]

    def mark_sent(self, delivery_id, recipient, attempts):
        self.deliveries[delivery_id].update(
            status="sent", recipient=recipient, attempts=attempts, last_error=None,
            sent_at=datetime.now(timezone.utc))

    def mark_failed(self, delivery_id, status, attempts, error, next_attempt_at, recipient=None):
        row = self.deliveries[delivery_id]
        row.update(status=status, attempts=attempts, last_error=error)
        if next_attempt_at is not None:
            row["next_attempt_at"] = next_attempt_at

    def defer(self, delivery_id, error, next_attempt_at):
        self.deliveries[delivery_id].update(
            status="pending", last_error=error, next_attempt_at=next_attempt_at)

    def discard(self, delivery_id):
        del self.deliveries[delivery_id]

    # helpers for assertions
    def by_channel(self, channel):
        return [d for d in self.deliveries.values() if d["channel"] == channel]


DEFAULT_TEMPLATES = {
    ("order.confirmed", "email"): {
        "subject": "Order {{ data.order_number }} confirmed",
        "body": "Hello {{ recipient_name }}, total {{ data.total_cents | money }} {{ data.currency }}",
    },
    ("shipment.shipped", "email"): {
        "subject": "Order {{ order.order_number if order else data.order_id }} shipped",
        "body": "Hello {{ recipient_name }}, tracking {{ data.tracking_number }}",
    },
    ("stock.low", "email"): {
        "subject": "Low stock: {{ data.sku }}",
        "body": "{{ data.available }} left",
    },
}
