"""Which events we care about and how they are serialised for webhooks."""
import json
from datetime import datetime, timezone

ORDER_CONFIRMED = "order.confirmed"
ORDER_CANCELLED = "order.cancelled"
SHIPMENT_SHIPPED = "shipment.shipped"
SHIPMENT_DELIVERED = "shipment.delivered"
SHIPMENT_EXCEPTION = "shipment.exception"
STOCK_LOW = "stock.low"

# Events that produce notifications.
HANDLED = (
    ORDER_CONFIRMED,
    ORDER_CANCELLED,
    SHIPMENT_SHIPPED,
    SHIPMENT_DELIVERED,
    SHIPMENT_EXCEPTION,
    STOCK_LOW,
)

# Bound to the queue but only logged.
LOGGED_ONLY = ("order.created",)

BINDINGS = HANDLED + LOGGED_ONLY

# The consignee gets a copy of these (order ship_to.email).
SHIP_TO_EVENTS = (SHIPMENT_SHIPPED, SHIPMENT_DELIVERED)

# The e-mail needs the order from core-api (order number, ship_to).
ORDER_LOOKUP_EVENTS = (SHIPMENT_SHIPPED, SHIPMENT_DELIVERED, SHIPMENT_EXCEPTION)


def isoformat(value):
    """ISO-8601 UTC with a trailing Z; strings are passed through."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        value = datetime.fromtimestamp(value, tz=timezone.utc)
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        value = value.astimezone(timezone.utc)
        timespec = "milliseconds" if value.microsecond else "seconds"
        return value.isoformat(timespec=timespec).replace("+00:00", "Z")
    return str(value)


def envelope(event):
    """The public form of an event: what webhook receivers get."""
    return {
        "id": str(event.id),
        "type": event.type,
        "occurred_at": isoformat(event.occurred_at),
        "data": event.data,
    }


def serialize(event):
    return json.dumps(envelope(event), separators=(",", ":"), ensure_ascii=False)
