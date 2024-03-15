"""Which events we care about."""

ORDER_CONFIRMED = "order.confirmed"
ORDER_CANCELLED = "order.cancelled"

# Events that produce a mail.
HANDLED = (
    ORDER_CONFIRMED,
    ORDER_CANCELLED,
)

# Bound to the queue but only logged.
LOGGED_ONLY = ("order.created",)

BINDINGS = HANDLED + LOGGED_ONLY
