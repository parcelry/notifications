"""Customer and order lookups in core-api."""
import logging
import threading
import time

from parcelry_common.http import CoreClient, ServiceError

log = logging.getLogger("mailer.core")


class CoreUnavailable(Exception):
    """core-api could not answer; try again later."""


def build_client(config):
    # TODO(NOTIF-112): static X-Internal-Token; service JWTs need
    # parcelry-common 2.x.
    return CoreClient(config.core_api_url, config.internal_api_token, timeout=5)


class CoreDirectory:
    """Read-through cache in front of the core-api client.

    Entries live for a minute: a burst of events for one customer costs one
    lookup, and a changed contact address is picked up soon enough.
    Lookups that find nothing return None and are cached as well.
    """

    def __init__(self, client, ttl=60, clock=time.monotonic):
        self.client = client
        self.ttl = ttl
        self._clock = clock
        self._lock = threading.Lock()
        self._cache = {}

    def get_customer(self, customer_id):
        return self._lookup("customer", str(customer_id), self.client.get_customer)

    def get_order(self, order_id):
        return self._lookup("order", str(order_id), self.client.get_order)

    def _lookup(self, kind, key, fetch):
        now = self._clock()
        with self._lock:
            hit = self._cache.get((kind, key))
            if hit is not None and hit[0] > now:
                return hit[1]

        try:
            value = fetch(key)
        except ServiceError as exc:
            if exc.status == 404:
                value = None
            else:
                # status 0: no answer at all (the client has already retried)
                raise CoreUnavailable("%s %s: %s %s" % (kind, key, exc.status, exc.code))

        with self._lock:
            self._cache[(kind, key)] = (now + self.ttl, value)
            if len(self._cache) > 5000:
                self._evict(now)
        return value

    def _evict(self, now):
        for key in [k for k, (expires, _) in self._cache.items() if expires <= now]:
            del self._cache[key]

    def clear(self):
        with self._lock:
            self._cache.clear()
