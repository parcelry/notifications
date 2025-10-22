"""Turn one platform event into notifications."""
import logging
import uuid
from collections import namedtuple

from notifications import events

log = logging.getLogger("mailer.dispatch")

EMAIL = "email"
WEBHOOK = "webhook"

# recipient_key values for e-mail. The address itself is looked up at send
# time, the key is what makes a redelivered event a no-op.
CONTACT = "contact"
SHIP_TO = "ship_to"

Planned = namedtuple("Planned", "channel recipient_key recipient subscription_id")


def as_uuid(value):
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return None


def email_wanted(preferences, event_type):
    if not preferences.get("email_enabled", True):
        return False
    return (preferences.get("events") or {}).get(event_type, True) is not False


def subscription_matches(subscription, event_type):
    types = subscription.get("event_types") or []
    return "*" in types or event_type in types


def plan(event_type, preferences, subscriptions):
    """Notifications for one event, in the order they are attempted."""
    planned = []
    if event_type not in events.HANDLED:
        return planned

    if email_wanted(preferences, event_type):
        planned.append(Planned(EMAIL, CONTACT, "", None))
        if event_type in events.SHIP_TO_EVENTS:
            planned.append(Planned(EMAIL, SHIP_TO, "", None))

    for sub in subscriptions:
        if subscription_matches(sub, event_type):
            planned.append(Planned(WEBHOOK, str(sub["id"]), sub["url"], sub["id"]))
    return planned


class Dispatcher:
    def __init__(self, store, deliverer):
        self.store = store
        self.deliverer = deliverer

    def handle(self, event):
        """Consumer callback. Returns the ids of the deliveries created."""
        if event.type in events.LOGGED_ONLY:
            log.info("event %s %s received, no notification configured", event.type, event.id)
            return []
        if event.type not in events.HANDLED:
            log.debug("ignoring event %s %s", event.type, event.id)
            return []

        data = event.data or {}
        customer_id = as_uuid(data.get("customer_id"))
        if customer_id is None:
            log.warning("event %s %s has no usable customer_id, dropped", event.type, event.id)
            return []

        payload = events.serialize(event)
        created = []
        # The rows are committed before anything is sent: once this block is
        # left the message can be acked, the retry job owns whatever is not
        # delivered by the attempt below.
        with self.store.transaction():
            preferences = self.store.get_preferences(customer_id)
            subscriptions = self.store.matching_subscriptions(customer_id, event.type)
            for item in plan(event.type, preferences, subscriptions):
                delivery_id = self.store.create_delivery(
                    event_id=str(event.id),
                    event_type=event.type,
                    customer_id=customer_id,
                    channel=item.channel,
                    recipient_key=item.recipient_key,
                    payload=payload,
                    recipient=item.recipient,
                    order_id=as_uuid(data.get("order_id")),
                    subscription_id=item.subscription_id,
                )
                if delivery_id is None:
                    log.info("event %s already handled for %s/%s",
                             event.id, item.channel, item.recipient_key)
                    continue
                created.append(delivery_id)

        for delivery_id in created:
            try:
                self.deliverer.attempt(delivery_id)
            except Exception:
                log.exception("delivery %s: first attempt crashed, left for the retry job",
                              delivery_id)
        return created
