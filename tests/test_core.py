import unittest

from parcelry_common.http import ServiceError

from notifications.core import CoreDirectory, CoreUnavailable


class FakeClient:
    def __init__(self):
        self.calls = 0
        self.error = None
        self.customers = {"c-1": {"id": "c-1", "contact_email": "ops@acme.example"}}

    def get_customer(self, customer_id):
        self.calls += 1
        if self.error is not None:
            raise self.error
        if customer_id not in self.customers:
            raise ServiceError(404, "not_found", "customer not found")
        return self.customers[customer_id]

    get_order = get_customer


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class CoreDirectoryTest(unittest.TestCase):
    def setUp(self):
        self.client = FakeClient()
        self.clock = Clock()
        self.directory = CoreDirectory(self.client, ttl=60, clock=self.clock)

    def test_second_lookup_within_a_minute_is_cached(self):
        first = self.directory.get_customer("c-1")
        self.clock.now += 59
        second = self.directory.get_customer("c-1")
        self.assertEqual(first, second)
        self.assertEqual(self.client.calls, 1)

    def test_cache_expires(self):
        self.directory.get_customer("c-1")
        self.clock.now += 61
        self.directory.get_customer("c-1")
        self.assertEqual(self.client.calls, 2)

    def test_not_found_is_none_and_cached(self):
        self.assertIsNone(self.directory.get_customer("nope"))
        self.assertIsNone(self.directory.get_customer("nope"))
        self.assertEqual(self.client.calls, 1)

    def test_customers_and_orders_do_not_share_entries(self):
        self.directory.get_customer("c-1")
        self.directory.get_order("c-1")
        self.assertEqual(self.client.calls, 2)

    def test_unreachable_core_is_not_cached(self):
        self.client.error = ServiceError(0, "unreachable", "connection refused")
        with self.assertRaises(CoreUnavailable):
            self.directory.get_customer("c-1")
        self.client.error = None
        self.assertEqual(self.directory.get_customer("c-1")["id"], "c-1")

    def test_server_error_is_unavailable(self):
        self.client.error = ServiceError(503, "http_503", "Service Unavailable")
        with self.assertRaises(CoreUnavailable):
            self.directory.get_customer("c-1")

    def test_uuid_keys_are_normalised(self):
        import uuid
        key = uuid.uuid4()
        self.client.customers[str(key)] = {"id": str(key)}
        self.directory.get_customer(key)
        self.directory.get_customer(str(key))
        self.assertEqual(self.client.calls, 1)


if __name__ == "__main__":
    unittest.main()
