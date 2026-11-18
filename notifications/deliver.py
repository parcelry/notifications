"""One attempt at sending a stored delivery."""
import json
import logging
from datetime import datetime, timedelta, timezone

import psycopg2

from notifications import backoff, events
from notifications.core import CoreUnavailable
from notifications.dispatch import EMAIL, SHIP_TO, WEBHOOK
from notifications.mailer import MailError
from notifications.templating import RenderError, render
from notifications.webhooks import WebhookError

log = logging.getLogger("mailer.deliver")

# How long a delivery waits when core-api could not be asked for the
# customer. These do not count as attempts.
CORE_RETRY_SECONDS = 30

SENT = "sent"
FAILED = "failed"
DEAD = "dead"
PENDING = "pending"
DISCARDED = "discarded"


class PermanentError(Exception):
    """Retrying cannot help (customer gone, subscription removed, ...)."""


def utcnow():
    return datetime.now(timezone.utc)


class Deliverer:
    def __init__(self, store, core, mailer, webhook_sender, retry_base_seconds=30, now=utcnow):
        self.store = store
        self.core = core
        self.mailer = mailer
        self.webhook_sender = webhook_sender
        self.retry_base_seconds = retry_base_seconds
        self.now = now

    def attempt(self, delivery_id):
        """Try to send. Returns the resulting status, None if there was
        nothing to do (already sent, or being handled elsewhere)."""
        with self.store.transaction():
            row = self.store.claim(delivery_id)
            if row is None:
                return None
            try:
                if row["channel"] == WEBHOOK:
                    recipient = self._send_webhook(row)
                elif row["channel"] == EMAIL:
                    recipient = self._send_email(row)
                    if recipient is None:
                        self.store.discard(row["id"])
                        return DISCARDED
                else:
                    # TODO(NOTIF-77): sms never got a provider, rows of that
                    # channel can only come from manual inserts.
                    raise PermanentError("channel %s is not supported" % row["channel"])
            except CoreUnavailable as exc:
                log.warning("delivery %s: core-api unavailable (%s), staying pending",
                            row["id"], exc)
                self.store.defer(row["id"], "core-api unavailable: %s" % exc,
                                 self.now() + timedelta(seconds=CORE_RETRY_SECONDS))
                return PENDING
            except PermanentError as exc:
                log.warning("delivery %s: %s, giving up", row["id"], exc)
                self.store.mark_failed(row["id"], DEAD, row["attempts"] + 1, str(exc), None)
                return DEAD
            except psycopg2.Error:
                raise
            except (MailError, WebhookError, RenderError) as exc:
                return self._failed(row, str(exc))
            except Exception as exc:
                log.exception("delivery %s: unexpected error", row["id"])
                return self._failed(row, "%s: %s" % (exc.__class__.__name__, exc))
            self.store.mark_sent(row["id"], recipient, row["attempts"] + 1)
            return SENT

    def _failed(self, row, error):
        attempts = row["attempts"] + 1
        if backoff.exhausted(attempts):
            log.error("delivery %s: attempt %d failed (%s), marking dead",
                      row["id"], attempts, error)
            self.store.mark_failed(row["id"], DEAD, attempts, error, None)
            return DEAD
        retry_at = backoff.next_attempt_at(self.now(), attempts, self.retry_base_seconds)
        log.warning("delivery %s: attempt %d failed (%s), next try at %s",
                    row["id"], attempts, error, events.isoformat(retry_at))
        self.store.mark_failed(row["id"], FAILED, attempts, error, retry_at)
        return FAILED

    # -- channels --------------------------------------------------------

    def _send_webhook(self, row):
        sub = None
        if row["subscription_id"] is not None:
            sub = self.store.get_subscription(row["subscription_id"])
        if sub is None:
            raise PermanentError("webhook subscription was deleted")
        if not sub["active"]:
            raise PermanentError("webhook subscription is inactive")
        self.webhook_sender.send(
            url=sub["url"],
            secret=sub["secret"],
            body=row["payload"],
            event_type=row["event_type"],
            delivery_id=row["id"],
        )
        return sub["url"]

    def _send_email(self, row):
        """Returns the address the mail went to, None if there is nobody to
        send this one to."""
        envelope = json.loads(row["payload"])
        data = envelope.get("data") or {}

        customer = self.core.get_customer(row["customer_id"])
        if customer is None:
            raise PermanentError("customer %s not found in core-api" % row["customer_id"])

        order = None
        if row["event_type"] in events.ORDER_LOOKUP_EVENTS and row["order_id"] is not None:
            order = self.core.get_order(row["order_id"])

        contact_email = (customer.get("contact_email") or "").strip()
        if row["recipient_key"] == SHIP_TO:
            ship_to = (order or {}).get("ship_to") or data.get("ship_to") or {}
            recipient = (ship_to.get("email") or "").strip()
            recipient_name = ship_to.get("name") or customer.get("name")
            if not recipient or recipient.lower() == contact_email.lower():
                return None
        else:
            recipient = contact_email
            recipient_name = customer.get("name")
            if not recipient:
                raise PermanentError("customer %s has no contact_email" % row["customer_id"])

        template = self.store.get_template(row["event_type"], EMAIL)
        if template is None:
            raise PermanentError("no e-mail template for %s" % row["event_type"])

        subject, body = render(template, {
            "data": data,
            "customer": customer,
            "order": order,
            "recipient_name": recipient_name,
            "event_type": row["event_type"],
            "occurred_at": envelope.get("occurred_at"),
        })
        self.mailer.send(recipient, subject, body, headers={
            "X-Parcelry-Event": row["event_type"],
            "X-Parcelry-Delivery": str(row["id"]),
        })
        return recipient
