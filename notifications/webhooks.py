import logging

import requests

from notifications import __version__, signing

log = logging.getLogger("mailer.webhooks")


class WebhookError(Exception):
    pass


class WebhookSender:
    def __init__(self, timeout=5, session=None):
        self.timeout = timeout
        self.session = session or requests.Session()

    def send(self, url, secret, body, event_type, delivery_id):
        """POST the already serialised body. Anything but a 2xx is a failure."""
        if isinstance(body, str):
            body = body.encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "parcelry-notifications/%s" % __version__,
            signing.EVENT_HEADER: event_type,
            signing.DELIVERY_HEADER: str(delivery_id),
            signing.SIGNATURE_HEADER: signing.sign(secret, body),
        }
        try:
            resp = self.session.post(
                url, data=body, headers=headers, timeout=self.timeout, allow_redirects=False
            )
        except requests.RequestException as exc:
            raise WebhookError("%s: %s" % (exc.__class__.__name__, exc)) from exc
        if not 200 <= resp.status_code < 300:
            raise WebhookError("receiver answered HTTP %d" % resp.status_code)
        log.info("webhook delivered url=%s event=%s delivery=%s", url, event_type, delivery_id)
