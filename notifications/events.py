"""Which events we care about."""

ORDER_CONFIRMED = "order.confirmed"
ORDER_CANCELLED = "order.cancelled"
SHIPMENT_SHIPPED = "shipment.shipped"
SHIPMENT_DELIVERED = "shipment.delivered"

# Events that produce a mail.
HANDLED = (
    ORDER_CONFIRMED,
    ORDER_CANCELLED,
    SHIPMENT_SHIPPED,
    SHIPMENT_DELIVERED,
)

# Bound to the queue but only logged.
LOGGED_ONLY = ("order.created",)

BINDINGS = HANDLED + LOGGED_ONLY

# The consignee gets a copy of these (order ship_to.email).
SHIP_TO_EVENTS = (SHIPMENT_SHIPPED, SHIPMENT_DELIVERED)
