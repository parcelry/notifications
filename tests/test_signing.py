import hashlib
import hmac
import unittest

from notifications import signing
from notifications.webhooks import WebhookError, WebhookSender


class SignTest(unittest.TestCase):
    def test_known_vector(self):
        expected = "sha256=" + hmac.new(b"whsec_abc", b'{"id":"1"}', hashlib.sha256).hexdigest()
        self.assertEqual(signing.sign("whsec_abc", b'{"id":"1"}'), expected)

    def test_str_and_bytes_bodies_sign_the_same(self):
        self.assertEqual(signing.sign("s", "héllo"), signing.sign("s", "héllo".encode("utf-8")))

    def test_verify(self):
        sig = signing.sign("secret", b"body")
        self.assertTrue(signing.verify("secret", b"body", sig))
        self.assertFalse(signing.verify("other", b"body", sig))
        self.assertFalse(signing.verify("secret", b"tampered", sig))
        self.assertFalse(signing.verify("secret", b"body", None))


class _Response:
    def __init__(self, status_code):
        self.status_code = status_code


class _Session:
    def __init__(self, status_code=200):
        self.status_code = status_code
        self.requests = []

    def post(self, url, data=None, headers=None, timeout=None, allow_redirects=True):
        self.requests.append({"url": url, "data": data, "headers": headers, "timeout": timeout})
        return _Response(self.status_code)


class WebhookSenderTest(unittest.TestCase):
    def test_posts_exact_body_with_signature_headers(self):
        session = _Session()
        sender = WebhookSender(timeout=3, session=session)
        body = '{"id":"e1","type":"stock.low","occurred_at":"2026-11-20T10:00:00Z","data":{}}'
        sender.send("https://hooks.acme.example/in", "whsec_abc", body, "stock.low", "d-1")

        sent = session.requests[0]
        self.assertEqual(sent["data"], body.encode("utf-8"))
        self.assertEqual(sent["timeout"], 3)
        self.assertEqual(sent["headers"]["X-Parcelry-Event"], "stock.low")
        self.assertEqual(sent["headers"]["X-Parcelry-Delivery"], "d-1")
        self.assertTrue(signing.verify("whsec_abc", sent["data"],
                                       sent["headers"]["X-Parcelry-Signature"]))

    def test_non_2xx_is_an_error(self):
        sender = WebhookSender(session=_Session(status_code=302))
        with self.assertRaises(WebhookError):
            sender.send("https://hooks.acme.example/in", "s", "{}", "stock.low", "d-1")


if __name__ == "__main__":
    unittest.main()
