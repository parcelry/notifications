"""Event handlers: one mail per event."""
import logging

from notifications import events
from notifications.mailer import MailError
from notifications.templating import RenderError, render

log = logging.getLogger("mailer.handlers")


class Handler:
    def __init__(self, database, core, mailer):
        self.db = database
        self.core = core
        self.mailer = mailer

    def handle(self, event):
        if event.type not in events.HANDLED:
            log.info("ignoring event %s %s", event.type, event.id)
            return
        data = event.data or {}
        customer_id = data.get("customer_id")
        if not customer_id:
            log.warning("event %s %s has no customer_id, dropped", event.type, event.id)
            return

        with self.db.transaction() as cur:
            cur.execute(
                "INSERT INTO processed_events (event_id) VALUES (%s) ON CONFLICT DO NOTHING",
                (str(event.id),),
            )
            if cur.rowcount == 0:
                log.info("event %s already handled", event.id)
                return
            if not self._email_wanted(cur, customer_id, event.type):
                log.info("customer %s does not want mail for %s", customer_id, event.type)
                return

            customer = self.core.get_customer(customer_id)
            recipients = [(customer["contact_email"], customer["name"])]
            order = None
            if event.type in events.SHIP_TO_EVENTS:
                order = self.core.get_order(data["order_id"])
                consignee = order.get("ship_to") or {}
                if consignee.get("email"):
                    recipients.append((consignee["email"], consignee.get("name")))

            cur.execute(
                "SELECT subject, body FROM templates WHERE event_type = %s AND channel = 'email'",
                (event.type,),
            )
            template = cur.fetchone()
            for address, name in recipients:
                status, error = "sent", None
                try:
                    subject, body = render(template, {
                        "data": data, "customer": customer, "recipient_name": name,
                        "order": order,
                    })
                    self.mailer.send(address, subject, body)
                except (MailError, RenderError) as exc:
                    log.error("mail for event %s to %s failed: %s", event.id, address, exc)
                    status, error = "failed", str(exc)
                cur.execute(
                    "INSERT INTO deliveries (customer_id, event_type, event_id, recipient, status, "
                    "attempts, last_error, sent_at) "
                    "VALUES (%s, %s, %s, %s, %s, 1, %s, CASE WHEN %s = 'sent' THEN now() END)",
                    (customer_id, event.type, str(event.id), address, status, error, status),
                )

    def _email_wanted(self, cur, customer_id, event_type):
        cur.execute(
            "SELECT email_enabled, events FROM preferences WHERE customer_id = %s",
            (customer_id,),
        )
        row = cur.fetchone()
        if row is None:
            return True
        if not row["email_enabled"]:
            return False
        return (row["events"] or {}).get(event_type, True) is not False
