import json
import unittest
import uuid

from notifications import dispatch, signing
from notifications.deliver import Deliverer
from notifications.dispatch import Dispatcher
from notifications.retry import RetryJob
from tests import fakes
from tests.fakes import CUSTOMER_ID, OTHER_CUSTOMER_ID, FakeEvent


def subscription(event_types=("*",), customer_id=CUSTOMER_ID, active=True):
    return {"id": uuid.uuid4(), "customer_id": customer_id, "url": "https://hooks.acme.example/in",
            "event_types": list(event_types), "secret": "whsec_test", "active": active}


class PreferenceFilterTest(unittest.TestCase):
    def test_default_is_everything(self):
        self.assertTrue(dispatch.email_wanted({}, "order.confirmed"))
        self.assertTrue(dispatch.email_wanted({"email_enabled": True, "events": {}}, "stock.low"))

    def test_email_disabled_wins(self):
        prefs = {"email_enabled": False, "events": {"stock.low": True}}
        self.assertFalse(dispatch.email_wanted(prefs, "stock.low"))

    def test_single_event_switched_off(self):
        prefs = {"email_enabled": True, "events": {"stock.low": False}}
        self.assertFalse(dispatch.email_wanted(prefs, "stock.low"))
        self.assertTrue(dispatch.email_wanted(prefs, "order.confirmed"))


class PlanTest(unittest.TestCase):
    def test_contact_mail_and_matching_webhooks(self):
        subs = [subscription(["order.confirmed"]), subscription(["stock.low"]), subscription()]
        planned = dispatch.plan("order.confirmed", {}, subs)
        self.assertEqual([(p.channel, p.recipient_key) for p in planned], [
            ("email", "contact"),
            ("webhook", str(subs[0]["id"])),
            ("webhook", str(subs[2]["id"])),
        ])

    def test_consignee_copy_for_shipped_and_delivered(self):
        for event_type in ("shipment.shipped", "shipment.delivered"):
            keys = [p.recipient_key for p in dispatch.plan(event_type, {}, [])]
            self.assertEqual(keys, ["contact", "ship_to"])
        self.assertEqual([p.recipient_key for p in dispatch.plan("shipment.exception", {}, [])],
                         ["contact"])

    def test_preferences_do_not_silence_webhooks(self):
        planned = dispatch.plan("stock.low", {"email_enabled": False}, [subscription()])
        self.assertEqual([p.channel for p in planned], ["webhook"])

    def test_unhandled_event_plans_nothing(self):
        self.assertEqual(dispatch.plan("order.created", {}, [subscription()]), [])


class FanOutTest(unittest.TestCase):
    def setUp(self):
        self.store = fakes.FakeStore()
        self.store.templates = dict(fakes.DEFAULT_TEMPLATES)
        self.core = fakes.FakeCore()
        self.mailer = fakes.FakeMailer()
        self.webhooks = fakes.FakeWebhookSender()
        self.deliverer = Deliverer(self.store, self.core, self.mailer, self.webhooks)
        self.dispatcher = Dispatcher(self.store, self.deliverer)

    def test_order_confirmed_mails_contact_and_posts_webhook(self):
        self.store.subscriptions.append(subscription())
        event = fakes.order_confirmed()
        created = self.dispatcher.handle(event)

        self.assertEqual(len(created), 2)
        self.assertEqual(len(self.mailer.sent), 1)
        mail = self.mailer.sent[0]
        self.assertEqual(mail["to"], "ops@acme.example")
        self.assertEqual(mail["subject"], "Order PO-000042 confirmed")
        self.assertIn("259.00 EUR", mail["body"])

        self.assertEqual(len(self.webhooks.calls), 1)
        call = self.webhooks.calls[0]
        body = json.loads(call["body"])
        self.assertEqual(sorted(body), ["data", "id", "occurred_at", "type"])
        self.assertEqual(body["id"], event.id)
        self.assertEqual(body["data"]["order_number"], "PO-000042")
        self.assertEqual(call["secret"], "whsec_test")
        self.assertTrue(signing.verify("whsec_test", call["body"],
                                       signing.sign(call["secret"], call["body"])))
        self.assertEqual({d["status"] for d in self.store.deliveries.values()}, {"sent"})

    def test_shipped_also_mails_the_consignee(self):
        self.dispatcher.handle(fakes.shipment_shipped())
        self.assertEqual([m["to"] for m in self.mailer.sent],
                         ["ops@acme.example", "jo@consignee.example"])
        self.assertEqual(self.mailer.sent[0]["subject"], "Order PO-000042 shipped")
        self.assertIn("Hello Jo Consignee", self.mailer.sent[1]["body"])

    def test_no_consignee_copy_without_address(self):
        self.core.orders[fakes.ORDER_ID] = fakes.order(email=None)
        self.dispatcher.handle(fakes.shipment_shipped())
        self.assertEqual([m["to"] for m in self.mailer.sent], ["ops@acme.example"])
        self.assertEqual(len(self.store.deliveries), 1)

    def test_no_consignee_copy_when_same_as_contact(self):
        self.core.orders[fakes.ORDER_ID] = fakes.order(email="OPS@acme.example")
        self.dispatcher.handle(fakes.shipment_shipped())
        self.assertEqual(len(self.mailer.sent), 1)

    def test_duplicate_event_sends_nothing_new(self):
        self.store.subscriptions.append(subscription())
        event = fakes.stock_low()
        self.dispatcher.handle(event)
        again = self.dispatcher.handle(event)
        self.assertEqual(again, [])
        self.assertEqual(len(self.mailer.sent), 1)
        self.assertEqual(len(self.webhooks.calls), 1)

    def test_order_created_is_only_logged(self):
        self.store.subscriptions.append(subscription())
        event = FakeEvent("order.created", {"customer_id": CUSTOMER_ID, "order_id": fakes.ORDER_ID})
        self.assertEqual(self.dispatcher.handle(event), [])
        self.assertEqual(self.store.deliveries, {})

    def test_event_without_customer_is_dropped(self):
        self.assertEqual(self.dispatcher.handle(FakeEvent("stock.low", {"sku": "A"})), [])
        self.assertEqual(self.core.calls, [])

    def test_other_customers_webhooks_are_not_called(self):
        self.store.subscriptions.append(subscription(customer_id=OTHER_CUSTOMER_ID))
        self.dispatcher.handle(fakes.stock_low())
        self.assertEqual(self.webhooks.calls, [])

    def test_email_switched_off_still_posts_webhook(self):
        self.store.preferences[CUSTOMER_ID] = {"email_enabled": True, "events": {"stock.low": False}}
        self.store.subscriptions.append(subscription(["stock.low"]))
        self.dispatcher.handle(fakes.stock_low())
        self.assertEqual(self.mailer.sent, [])
        self.assertEqual(len(self.webhooks.calls), 1)

    def test_core_down_keeps_mail_pending_and_webhook_goes_out(self):
        self.store.subscriptions.append(subscription())
        self.core.down = True
        self.dispatcher.handle(fakes.order_confirmed())

        (mail,) = self.store.by_channel("email")
        self.assertEqual(mail["status"], "pending")
        self.assertEqual(mail["attempts"], 0)
        self.assertIn("core-api unavailable", mail["last_error"])
        self.assertEqual(self.store.by_channel("webhook")[0]["status"], "sent")

        # core is back: the retry job finishes the mail
        self.core.down = False
        self.deliverer.attempt(mail["id"])
        self.assertEqual(self.store.deliveries[mail["id"]]["status"], "sent")
        self.assertEqual(self.mailer.sent[0]["to"], "ops@acme.example")

    def test_unknown_customer_is_dead(self):
        self.core.customers.clear()
        self.dispatcher.handle(fakes.stock_low())
        (mail,) = self.store.by_channel("email")
        self.assertEqual(mail["status"], "dead")
        self.assertIn("not found", mail["last_error"])

    def test_smtp_failure_is_failed_with_backoff(self):
        self.mailer.fail = True
        self.dispatcher.handle(fakes.stock_low())
        (mail,) = self.store.by_channel("email")
        self.assertEqual(mail["status"], "failed")
        self.assertEqual(mail["attempts"], 1)
        self.assertEqual(mail["last_error"], "smtp down")

    def test_webhook_dies_after_six_attempts(self):
        self.store.subscriptions.append(subscription())
        self.store.preferences[CUSTOMER_ID] = {"email_enabled": False, "events": {}}
        self.webhooks.fail_times = 99
        (delivery_id,) = self.dispatcher.handle(fakes.stock_low())

        statuses = ["failed"]
        for _ in range(5):
            statuses.append(self.deliverer.attempt(delivery_id))
        self.assertEqual(statuses, ["failed"] * 5 + ["dead"])
        self.assertEqual(self.store.deliveries[delivery_id]["attempts"], 6)
        self.assertIsNone(self.deliverer.attempt(delivery_id))

    def test_deleted_subscription_kills_the_delivery(self):
        sub = subscription()
        self.store.subscriptions.append(sub)
        self.webhooks.fail_times = 1
        self.store.preferences[CUSTOMER_ID] = {"email_enabled": False, "events": {}}
        (delivery_id,) = self.dispatcher.handle(fakes.stock_low())
        self.store.subscriptions.remove(sub)
        self.assertEqual(self.deliverer.attempt(delivery_id), "dead")

    def test_broken_template_counts_as_failed_attempt(self):
        self.store.templates[("stock.low", "email")] = {"subject": "{% if data.sku %}oops",
                                                        "body": "x"}
        self.dispatcher.handle(fakes.stock_low())
        (mail,) = self.store.by_channel("email")
        self.assertEqual(mail["status"], "failed")

    def test_retry_job_only_takes_due_deliveries(self):
        self.store.subscriptions.append(subscription())
        self.store.preferences[CUSTOMER_ID] = {"email_enabled": False, "events": {}}
        self.webhooks.fail_times = 1
        (delivery_id,) = self.dispatcher.handle(fakes.stock_low())

        job = RetryJob(self.store, self.deliverer)
        self.assertEqual(job.run_once(), {})  # backoff not over yet

        self.store.deliveries[delivery_id]["next_attempt_at"] = \
            self.store.deliveries[delivery_id]["next_attempt_at"].replace(year=2020)
        self.assertEqual(job.run_once(), {delivery_id: "sent"})
        self.assertEqual(self.store.deliveries[delivery_id]["attempts"], 2)


class WireFormatTest(unittest.TestCase):
    """Events as they come out of parcelry_common's decode()."""

    V2 = {
        "id": "0b9c2f0e-aaaa-4bbb-8ccc-000000000001",
        "type": "stock.low",
        "version": 2,
        "occurred_at": "2026-11-20T10:00:00Z",
        "source": "inventory",
        "correlation_id": None,
        "data": {"customer_id": CUSTOMER_ID, "sku": "TENT-2P", "warehouse_code": "AMS1",
                 "available": 3, "reorder_point": 5},
    }

    def deliver(self, wire):
        from parcelry_common.events import decode
        store = fakes.FakeStore()
        store.templates = dict(fakes.DEFAULT_TEMPLATES)
        store.subscriptions.append(subscription())
        webhooks = fakes.FakeWebhookSender()
        mailer = fakes.FakeMailer()
        deliverer = Deliverer(store, fakes.FakeCore(), mailer, webhooks)
        Dispatcher(store, deliverer).handle(decode(json.dumps(wire).encode("utf-8")))
        return mailer, webhooks

    def test_v2_only_envelope(self):
        mailer, webhooks = self.deliver(self.V2)
        self.assertEqual(mailer.sent[0]["subject"], "Low stock: TENT-2P")
        self.assertEqual(json.loads(webhooks.calls[0]["body"]), {
            "id": self.V2["id"], "type": "stock.low", "occurred_at": "2026-11-20T10:00:00Z",
            "data": self.V2["data"],
        })

    def test_envelope_with_legacy_keys_gives_the_same_webhook(self):
        wire = dict(self.V2, event="stock.low", timestamp=1795168800.0, payload=self.V2["data"])
        _, with_legacy = self.deliver(wire)
        _, without = self.deliver(self.V2)
        self.assertEqual(with_legacy.calls[0]["body"], without.calls[0]["body"])
