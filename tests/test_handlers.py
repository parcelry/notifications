import unittest
from contextlib import contextmanager

from notifications.handlers import Handler


class Event:
    def __init__(self, type, data, id="e-1"):
        self.id = id
        self.type = type
        self.data = data


class ExplodingDatabase:
    @contextmanager
    def transaction(self):
        raise AssertionError("database must not be touched")
        yield


class HandlerTest(unittest.TestCase):
    def test_unhandled_event_is_ignored(self):
        handler = Handler(ExplodingDatabase(), core=None, mailer=None)
        handler.handle(Event("order.created", {"customer_id": "c-1"}))

    def test_event_without_customer_is_dropped(self):
        handler = Handler(ExplodingDatabase(), core=None, mailer=None)
        handler.handle(Event("order.confirmed", {"order_number": "PO-000001"}))


if __name__ == "__main__":
    unittest.main()
