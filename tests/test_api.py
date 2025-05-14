import uuid

from notifications import signing
from tests.base import ApiTestCase, mint_token
from tests.fakes import CUSTOMER_ID, ORDER_ID, OTHER_CUSTOMER_ID


class HealthTest(ApiTestCase):
    def test_healthz(self):
        resp = self.client.get("/healthz")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json(), {"status": "ok"})

    def test_readyz(self):
        resp = self.client.get("/readyz")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json(), {"status": "ok"})

    def test_unknown_path_uses_error_envelope(self):
        resp = self.client.get("/v1/nope")
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(resp.get_json()["error"]["code"], "not_found")


class AuthTest(ApiTestCase):
    def assert_rejected(self, headers, status=401):
        resp = self.client.get("/v1/webhooks", headers=headers)
        self.assertEqual(resp.status_code, status, resp.get_data(as_text=True))
        self.assertIn("code", resp.get_json()["error"])
        return resp.get_json()["error"]["code"]

    def test_missing_token(self):
        self.assert_rejected({})

    def test_wrong_secret(self):
        self.assert_rejected(self.auth(secret="some-other-secret"))

    def test_wrong_issuer(self):
        self.assert_rejected(self.auth(iss="somebody-else"))

    def test_expired(self):
        self.assertEqual(self.assert_rejected(self.auth(ttl=-60)), "token_expired")

    def test_alg_none_is_refused(self):
        import base64
        import json

        def part(obj):
            return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()
        token = part({"alg": "none", "typ": "JWT"}) + "." + part(
            {"sub": "x", "role": "staff", "iss": "parcelry-core", "exp": 4102444800}) + "."
        self.assert_rejected({"Authorization": "Bearer " + token})

    def test_merchant_without_customer(self):
        token = mint_token("merchant_user", None)
        self.assert_rejected({"Authorization": "Bearer " + token}, status=403)

    def test_unknown_role(self):
        self.assert_rejected(self.auth(role="superuser"), status=403)


class WebhookApiTest(ApiTestCase):
    def create(self, headers=None, **body):
        body.setdefault("url", "https://hooks.acme.example/parcelry")
        return self.client.post("/v1/webhooks", json=body, headers=headers or self.auth())

    def test_create_returns_secret_once(self):
        resp = self.create(event_types=["order.confirmed", "shipment.shipped"])
        self.assertEqual(resp.status_code, 201, resp.get_data(as_text=True))
        created = resp.get_json()
        self.assertEqual(created["customer_id"], CUSTOMER_ID)
        self.assertEqual(created["event_types"], ["order.confirmed", "shipment.shipped"])
        self.assertTrue(created["active"])
        self.assertTrue(created["secret"].startswith("whsec_"))
        self.assertTrue(created["created_at"].endswith("Z"))

        listed = self.client.get("/v1/webhooks", headers=self.auth()).get_json()
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["items"][0]["id"], created["id"])
        self.assertNotIn("secret", listed["items"][0])

    def test_client_cannot_choose_the_secret(self):
        created = self.create(secret="mine").get_json()
        self.assertNotEqual(created["secret"], "mine")

    def test_event_types_default_to_wildcard(self):
        self.assertEqual(self.create().get_json()["event_types"], ["*"])

    def test_validation(self):
        for body in ({"url": "ftp://example.org/x"}, {"url": "not a url"}, {"url": None},
                     {"event_types": []}, {"event_types": ["order.exploded"]},
                     {"event_types": "order.confirmed"}, {"active": "yes"}):
            resp = self.create(**body)
            self.assertEqual(resp.status_code, 422, body)
            self.assertEqual(resp.get_json()["error"]["code"], "validation_error")

    def test_body_must_be_json_object(self):
        resp = self.client.post("/v1/webhooks", data="nope", headers=self.auth())
        self.assertEqual(resp.status_code, 400)

    def test_merchants_only_see_their_own(self):
        self.create()
        self.create(headers=self.auth(customer_id=OTHER_CUSTOMER_ID))
        mine = self.client.get("/v1/webhooks", headers=self.auth()).get_json()
        self.assertEqual(mine["total"], 1)
        self.assertEqual(mine["items"][0]["customer_id"], CUSTOMER_ID)

        everything = self.client.get("/v1/webhooks", headers=self.staff()).get_json()
        self.assertEqual(everything["total"], 2)
        filtered = self.client.get("/v1/webhooks?customer_id=" + OTHER_CUSTOMER_ID,
                                   headers=self.staff()).get_json()
        self.assertEqual([i["customer_id"] for i in filtered["items"]], [OTHER_CUSTOMER_ID])

    def test_merchant_cannot_create_for_someone_else(self):
        resp = self.create(customer_id=OTHER_CUSTOMER_ID)
        self.assertEqual(resp.status_code, 403)

    def test_staff_must_name_the_customer(self):
        resp = self.create(headers=self.staff())
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.get_json()["error"]["code"], "customer_id_required")
        resp = self.create(headers=self.staff(), customer_id=CUSTOMER_ID)
        self.assertEqual(resp.status_code, 201)

    def test_delete(self):
        created = self.create().get_json()
        other = self.auth(customer_id=OTHER_CUSTOMER_ID)
        self.assertEqual(self.client.delete("/v1/webhooks/" + created["id"], headers=other).status_code, 404)
        self.assertEqual(
            self.client.delete("/v1/webhooks/" + created["id"], headers=self.auth()).status_code, 204)
        self.assertEqual(
            self.client.delete("/v1/webhooks/" + created["id"], headers=self.auth()).status_code, 404)
        self.assertEqual(self.client.delete("/v1/webhooks/not-a-uuid", headers=self.auth()).status_code, 404)

    def test_pagination(self):
        for i in range(3):
            self.create(url="https://hooks.acme.example/%d" % i)
        page = self.client.get("/v1/webhooks?limit=2&offset=2", headers=self.auth()).get_json()
        self.assertEqual(page["total"], 3)
        self.assertEqual(len(page["items"]), 1)
        self.assertEqual(self.client.get("/v1/webhooks?limit=x", headers=self.auth()).status_code, 400)

    def test_secret_signs_like_the_worker_does(self):
        secret = self.create().get_json()["secret"]
        stored = self.query("SELECT secret FROM webhook_subscriptions")[0]["secret"]
        self.assertEqual(signing.sign(secret, b"{}"), signing.sign(stored, b"{}"))


class DeliveryApiTest(ApiTestCase):
    def insert(self, customer_id=CUSTOMER_ID, channel="email", status="sent", order_id=None,
               attempts=1, event_type="order.confirmed", next_attempt_at="2099-01-01T00:00:00Z"):
        delivery_id = str(uuid.uuid4())
        self.execute(
            "INSERT INTO deliveries (id, customer_id, channel, event_type, event_id, order_id, "
            "recipient, status, attempts, next_attempt_at, sent_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, CASE WHEN %s = 'sent' THEN now() END)",
            (delivery_id, customer_id, channel, event_type, str(uuid.uuid4()), order_id,
             "ops@acme.example", status, attempts, next_attempt_at, status))
        return delivery_id

    def test_list_shape(self):
        self.insert(order_id=ORDER_ID)
        body = self.client.get("/v1/deliveries", headers=self.auth()).get_json()
        self.assertEqual(body["total"], 1)
        item = body["items"][0]
        for key in ("id", "customer_id", "channel", "event_type", "event_id", "recipient",
                    "status", "attempts", "last_error", "created_at", "sent_at"):
            self.assertIn(key, item)
        self.assertEqual(item["order_id"], ORDER_ID)
        self.assertEqual(item["status"], "sent")
        self.assertTrue(item["sent_at"].endswith("Z"))

    def test_filters(self):
        self.insert(channel="email", status="sent", order_id=ORDER_ID)
        self.insert(channel="webhook", status="failed")
        self.insert(channel="webhook", status="dead", order_id=ORDER_ID)

        def total(query):
            resp = self.client.get("/v1/deliveries?" + query, headers=self.auth())
            self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))
            return resp.get_json()["total"]

        self.assertEqual(total("channel=webhook"), 2)
        self.assertEqual(total("status=dead"), 1)
        self.assertEqual(total("order_id=" + ORDER_ID), 2)
        self.assertEqual(total("channel=webhook&order_id=" + ORDER_ID), 1)
        for bad in ("channel=pigeon", "status=lost", "order_id=42"):
            resp = self.client.get("/v1/deliveries?" + bad, headers=self.auth())
            self.assertEqual(resp.status_code, 400, bad)

    def test_tenant_scoping(self):
        self.insert()
        self.insert(customer_id=OTHER_CUSTOMER_ID)
        self.assertEqual(self.client.get("/v1/deliveries", headers=self.auth()).get_json()["total"], 1)
        self.assertEqual(self.client.get("/v1/deliveries", headers=self.staff()).get_json()["total"], 2)
        resp = self.client.get("/v1/deliveries?customer_id=" + OTHER_CUSTOMER_ID, headers=self.auth())
        self.assertEqual(resp.status_code, 403)

    def test_retry_requeues_dead_delivery(self):
        delivery_id = self.insert(channel="webhook", status="dead", attempts=6)
        resp = self.client.post("/v1/deliveries/%s/retry" % delivery_id, headers=self.auth())
        self.assertEqual(resp.status_code, 202, resp.get_data(as_text=True))
        self.assertEqual(resp.get_json()["status"], "pending")
        row = self.query("SELECT status, attempts, next_attempt_at <= now() AS due FROM deliveries")[0]
        self.assertEqual(row, {"status": "pending", "attempts": 6, "due": True})

    def test_retry_refuses_sent(self):
        delivery_id = self.insert(status="sent")
        resp = self.client.post("/v1/deliveries/%s/retry" % delivery_id, headers=self.auth())
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.get_json()["error"]["code"], "already_sent")

    def test_retry_is_tenant_scoped(self):
        delivery_id = self.insert(customer_id=OTHER_CUSTOMER_ID, status="failed")
        resp = self.client.post("/v1/deliveries/%s/retry" % delivery_id, headers=self.auth())
        self.assertEqual(resp.status_code, 404)
        resp = self.client.post("/v1/deliveries/%s/retry" % delivery_id, headers=self.staff())
        self.assertEqual(resp.status_code, 202)


class TemplateApiTest(ApiTestCase):
    def test_list_has_all_defaults(self):
        body = self.client.get("/v1/templates", headers=self.auth("merchant_user")).get_json()
        self.assertEqual(body["total"], 6)
        self.assertEqual({i["channel"] for i in body["items"]}, {"email"})
        self.assertIn("stock.low", [i["event_type"] for i in body["items"]])

    def test_put_is_staff_only(self):
        resp = self.client.put("/v1/templates/stock.low", json={"subject": "s", "body": "b"},
                               headers=self.auth())
        self.assertEqual(resp.status_code, 403)

    def test_put_updates(self):
        resp = self.client.put("/v1/templates/stock.low",
                               json={"subject": "Low: {{ data.sku }}", "body": "{{ data.available }}"},
                               headers=self.staff())
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))
        self.assertEqual(resp.get_json()["subject"], "Low: {{ data.sku }}")
        rows = self.query("SELECT subject FROM templates WHERE event_type = 'stock.low'")
        self.assertEqual(rows, [{"subject": "Low: {{ data.sku }}"}])

    def test_put_rejects_broken_template(self):
        resp = self.client.put("/v1/templates/stock.low",
                               json={"subject": "ok", "body": "{% if x %}never closed"},
                               headers=self.staff())
        self.assertEqual(resp.status_code, 422)
        self.assertEqual(resp.get_json()["error"]["code"], "invalid_template")

    def test_put_unknown_event_type(self):
        resp = self.client.put("/v1/templates/order.created", json={"subject": "s", "body": "b"},
                               headers=self.staff())
        self.assertEqual(resp.status_code, 404)

    def test_put_requires_fields(self):
        resp = self.client.put("/v1/templates/stock.low", json={"subject": "s"}, headers=self.staff())
        self.assertEqual(resp.status_code, 422)


class PreferencesApiTest(ApiTestCase):
    def test_defaults(self):
        body = self.client.get("/v1/preferences", headers=self.auth()).get_json()
        self.assertTrue(body["email_enabled"])
        self.assertEqual(len(body["events"]), 6)
        self.assertTrue(all(body["events"].values()))

    def test_put_and_get(self):
        resp = self.client.put("/v1/preferences",
                               json={"email_enabled": True, "events": {"stock.low": False}},
                               headers=self.auth())
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))
        body = self.client.get("/v1/preferences", headers=self.auth()).get_json()
        self.assertFalse(body["events"]["stock.low"])
        self.assertTrue(body["events"]["order.confirmed"])

        other = self.client.get("/v1/preferences",
                                headers=self.auth(customer_id=OTHER_CUSTOMER_ID)).get_json()
        self.assertTrue(other["events"]["stock.low"])

    def test_validation(self):
        for body in ({"email_enabled": "no"}, {"events": {"order.exploded": False}},
                     {"events": {"stock.low": "off"}}, {"events": []}):
            resp = self.client.put("/v1/preferences", json=body, headers=self.auth())
            self.assertEqual(resp.status_code, 422, body)

    def test_staff_needs_customer_id(self):
        self.assertEqual(self.client.get("/v1/preferences", headers=self.staff()).status_code, 400)
        resp = self.client.put("/v1/preferences?customer_id=" + CUSTOMER_ID,
                               json={"email_enabled": False}, headers=self.staff())
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(self.client.get("/v1/preferences", headers=self.auth()).get_json()["email_enabled"])
