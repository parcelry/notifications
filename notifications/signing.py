import hashlib
import hmac

SIGNATURE_HEADER = "X-Parcelry-Signature"
EVENT_HEADER = "X-Parcelry-Event"
DELIVERY_HEADER = "X-Parcelry-Delivery"


def _bytes(value):
    return value.encode("utf-8") if isinstance(value, str) else value


def sign(secret, body):
    """Value of the X-Parcelry-Signature header for a request body."""
    digest = hmac.new(_bytes(secret), _bytes(body), hashlib.sha256).hexdigest()
    return "sha256=" + digest


def verify(secret, body, signature):
    if not signature:
        return False
    return hmac.compare_digest(sign(secret, body), signature)
