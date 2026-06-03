import json
from datetime import datetime, timedelta, timezone

from notifications import signing
from notifications.db import Database
from notifications.deliver import Deliverer
from notifications.dispatch import Dispatcher
from notifications.retry import RetryJob
from notifications.store import Store
from tests import fakes
from tests.base import DatabaseTestCase
from tests.fakes import CUSTOMER_ID, ORDER_ID, OTHER_CUSTOMER_ID


class Clock:
    def __init__(self):
        self.value = datetime.now(timezone.utc)

    def __call__(self):
        return self.value

    def advance(self, seconds):
        self.value += timedelta(seconds=seconds)


class WorkerTestCase(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        self.database = Database(self.config)
        self.addCleanup(self.database.close)
        self.store = Store(self.database)
        self.core = fakes.FakeCore()
        self.mailer = fakes.FakeMailer()
        self.webhooks = fakes.FakeWebhookSender()
        self.clock = Clock()
        self.deliverer = Deliverer(self.store, self.core, self.mailer, self.webhooks,
                                   retry_base_seconds=30, now=self.clock)
        self.dispatcher = Dispatcher(self.store, self.deliverer)
        self.retry = RetryJob(self.store, self.deliverer)

    def subscribe(self, event_types=("*",), customer_id=CUSTOMER_ID, active=True,
                  url="https://hooks.acme.example/in"):
        return self.query(
            "INSERT INTO webhook_subscriptions (customer_id, url, event_types, secret, active) "
            "VALUES (%s, %s, %s, 'whsec_test', %s) RETURNING id",
            (customer_id, url, list(event_types), active))[0]["id"]

    def make_due(self):
        self.execute("UPDATE deliveries SET next_attempt_at = now() - interval '1 second' "
                     "WHERE status IN ('pending', 'failed')")


class ConsumeTest(WorkerTestCase):
    def test_order_confirmed_end_to_end(self):
        sub_id = self.subscribe()
        event = fakes.order_confirmed()
        self.dispatcher.handle(event)

        rows = self.deliveries()
        self.assertEqual([(r["channel"], r["status"], r["attempts"]) for r in rows],
                         [("email", "sent", 1), ("webhook", "sent", 1)])
        mail, hook = rows
        self.assertEqual(mail["recipient"], "ops@acme.example")
        self.assertEqual(str(mail["order_id"]), ORDER_ID)
        self.assertEqual(mail["event_id"], event.id)
        self.assertIsNotNone(mail["sent_at"])
        self.assertEqual(hook["recipient"], "https://hooks.acme.example/in")
        self.assertEqual(hook["subscription_id"], sub_id)

        # default template from the migration
        sent = self.mailer.sent[0]
        self.assertEqual(sent["subject"], "Order PO-000042 confirmed")
        self.assertIn("Hello Acme Outdoor", sent["body"])
        self.assertIn("2 x TENT-2P", sent["body"])
        self.assertIn("Total: 259.00 EUR", sent["body"])
        self.assertEqual(sent["headers"]["X-Parcelry-Delivery"], str(mail["id"]))

        call = self.webhooks.calls[0]
        self.assertEqual(call["delivery_id"], hook["id"])
        self.assertEqual(json.loads(call["body"])["data"]["order_number"], "PO-000042")
        self.assertEqual(call["body"], hook["payload"])
        self.assertEqual(signing.sign("whsec_test", call["body"]),
                         signing.sign(call["secret"], hook["payload"]))

    def test_every_default_template_renders(self):
        cases = [
            fakes.order_confirmed(),
            fakes.FakeEvent("order.cancelled", {"order_id": ORDER_ID, "order_number": "PO-000042",
                                                "customer_id": CUSTOMER_ID, "reservation_id": None,
                                                "reason": "customer request"}),
            fakes.shipment_shipped(),
            fakes.FakeEvent("shipment.delivered", {"shipment_id": "s", "order_id": ORDER_ID,
                                                   "customer_id": CUSTOMER_ID,
                                                   "tracking_number": "NW123456",
                                                   "delivered_at": "2026-11-21T14:03:00Z"}),
            fakes.FakeEvent("shipment.exception", {"shipment_id": "s", "order_id": ORDER_ID,
                                                   "customer_id": CUSTOMER_ID,
                                                   "code": "label_failed",
                                                   "message": "Carrier rejected the address"}),
            fakes.stock_low(),
        ]
        for event in cases:
            self.dispatcher.handle(event)
        self.assertEqual({r["status"] for r in self.deliveries()}, {"sent"})
        subjects = [m["subject"] for m in self.mailer.sent if m["to"] == "ops@acme.example"]
        self.assertEqual(subjects, [
            "Order PO-000042 confirmed",
            "Order PO-000042 cancelled",
            "Your order PO-000042 is on its way",
            "Your order PO-000042 has been delivered",
            "Delivery problem with order PO-000042",
            "Low stock: TENT-2P in AMS1",
        ])
        consignee = [m["subject"] for m in self.mailer.sent if m["to"] == "jo@consignee.example"]
        self.assertEqual(len(consignee), 2)
        for mail in self.mailer.sent:
            self.assertNotIn("{{", mail["body"])
            self.assertTrue(mail["body"].rstrip().endswith("-- Parcelry"))

    def test_redelivered_event_is_a_noop(self):
        self.subscribe()
        event = fakes.shipment_shipped()
        self.dispatcher.handle(event)
        self.dispatcher.handle(event)
        self.assertEqual(len(self.deliveries()), 3)
        self.assertEqual(len(self.mailer.sent), 2)
        self.assertEqual(len(self.webhooks.calls), 1)
        self.assertEqual(len(self.query("SELECT 1 FROM processed_events")), 3)

    def test_subscription_filtering(self):
        self.subscribe(["stock.low"])
        self.subscribe(["order.confirmed"], url="https://hooks.acme.example/orders")
        self.subscribe(active=False, url="https://hooks.acme.example/off")
        self.subscribe(customer_id=OTHER_CUSTOMER_ID, url="https://hooks.other.example/in")
        self.dispatcher.handle(fakes.stock_low())
        self.assertEqual([c["url"] for c in self.webhooks.calls], ["https://hooks.acme.example/in"])

    def test_preferences_switch_off_mail(self):
        self.execute("INSERT INTO preferences (customer_id, email_enabled, events) "
                     "VALUES (%s, true, '{\"stock.low\": false}')", (CUSTOMER_ID,))
        self.dispatcher.handle(fakes.stock_low())
        self.dispatcher.handle(fakes.order_confirmed())
        self.assertEqual([m["subject"] for m in self.mailer.sent], ["Order PO-000042 confirmed"])
        self.assertEqual(len(self.deliveries()), 1)

    def test_order_created_leaves_no_trace(self):
        self.dispatcher.handle(fakes.FakeEvent("order.created", {"customer_id": CUSTOMER_ID}))
        self.assertEqual(self.deliveries(), [])
        self.assertEqual(self.query("SELECT 1 FROM processed_events"), [])


class RetryTest(WorkerTestCase):
    def test_core_down_then_retry_job_sends(self):
        self.core.down = True
        self.dispatcher.handle(fakes.shipment_shipped())

        rows = self.deliveries()
        self.assertEqual([(r["recipient_key"], r["status"], r["attempts"]) for r in rows],
                         [("contact", "pending", 0), ("ship_to", "pending", 0)])
        self.assertIn("core-api unavailable", rows[0]["last_error"])
        self.assertEqual(self.mailer.sent, [])

        # not due yet
        self.assertEqual(self.retry.run_once(), {})

        self.core.down = False
        self.make_due()
        results = self.retry.run_once()
        self.assertEqual(sorted(results.values()), ["sent", "sent"])
        self.assertEqual(sorted(m["to"] for m in self.mailer.sent),
                         ["jo@consignee.example", "ops@acme.example"])
        self.assertEqual({r["status"] for r in self.deliveries()}, {"sent"})

    def test_consignee_row_is_dropped_when_order_has_no_email(self):
        self.core.orders[ORDER_ID] = fakes.order(email=None)
        self.dispatcher.handle(fakes.shipment_shipped())
        self.assertEqual([r["recipient_key"] for r in self.deliveries()], ["contact"])

    def test_failing_webhook_is_retried_with_backoff_then_succeeds(self):
        self.subscribe()
        self.execute("INSERT INTO preferences (customer_id, email_enabled) VALUES (%s, false)",
                     (CUSTOMER_ID,))
        self.webhooks.fail_times = 2
        self.dispatcher.handle(fakes.stock_low())

        (row,) = self.deliveries()
        self.assertEqual((row["status"], row["attempts"]), ("failed", 1))
        self.assertEqual(row["last_error"], "receiver answered HTTP 500")
        self.assertEqual(row["next_attempt_at"], self.clock.value + timedelta(seconds=30))

        self.make_due()
        self.clock.advance(30)
        self.assertEqual(list(self.retry.run_once().values()), ["failed"])
        (row,) = self.deliveries()
        self.assertEqual(row["attempts"], 2)
        self.assertEqual(row["next_attempt_at"], self.clock.value + timedelta(seconds=60))

        self.make_due()
        self.assertEqual(list(self.retry.run_once().values()), ["sent"])
        (row,) = self.deliveries()
        self.assertEqual((row["status"], row["attempts"], row["last_error"]), ("sent", 3, None))
        self.assertEqual(len(self.webhooks.calls), 1)

    def test_dead_after_six_attempts(self):
        self.mailer.fail = True
        self.dispatcher.handle(fakes.stock_low())
        for _ in range(5):
            self.make_due()
            self.retry.run_once()
        (row,) = self.deliveries()
        self.assertEqual((row["status"], row["attempts"]), ("dead", 6))

        self.make_due()
        self.execute("UPDATE deliveries SET next_attempt_at = now() - interval '1 hour'")
        self.assertEqual(self.retry.run_once(), {})

    def test_manual_retry_of_dead_delivery_gets_one_more_attempt(self):
        self.mailer.fail = True
        self.dispatcher.handle(fakes.stock_low())
        self.execute("UPDATE deliveries SET status = 'dead', attempts = 6")
        # what POST /v1/deliveries/{id}/retry does
        self.execute("UPDATE deliveries SET status = 'pending', next_attempt_at = now()")
        self.mailer.fail = False
        self.assertEqual(list(self.retry.run_once().values()), ["sent"])
        self.assertEqual(self.deliveries()[0]["attempts"], 7)

    def test_deleted_subscription(self):
        sub_id = self.subscribe()
        self.execute("INSERT INTO preferences (customer_id, email_enabled) VALUES (%s, false)",
                     (CUSTOMER_ID,))
        self.webhooks.fail_times = 1
        self.dispatcher.handle(fakes.stock_low())
        self.execute("DELETE FROM webhook_subscriptions WHERE id = %s", (sub_id,))
        self.make_due()
        self.assertEqual(list(self.retry.run_once().values()), ["dead"])
        self.assertEqual(self.deliveries()[0]["last_error"], "webhook subscription was deleted")

    def test_locked_delivery_is_skipped(self):
        self.mailer.fail = True
        self.dispatcher.handle(fakes.stock_low())
        self.make_due()
        delivery_id = self.deliveries()[0]["id"]

        other = Store(Database(self.config))
        self.addCleanup(other.db.close)
        with other.transaction():
            self.assertIsNotNone(other.claim(delivery_id))
            self.assertEqual(self.retry.run_once(), {})
        self.assertEqual(len(self.retry.run_once()), 1)
