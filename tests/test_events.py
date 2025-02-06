import json
import unittest
from datetime import datetime, timedelta, timezone

from notifications import events
from tests.fakes import FakeEvent


class IsoformatTest(unittest.TestCase):
    def test_string_passes_through(self):
        self.assertEqual(events.isoformat("2026-11-20T10:00:00Z"), "2026-11-20T10:00:00Z")

    def test_datetime_is_converted_to_utc(self):
        cet = timezone(timedelta(hours=1))
        self.assertEqual(events.isoformat(datetime(2026, 11, 20, 11, 0, tzinfo=cet)),
                         "2026-11-20T10:00:00Z")

    def test_naive_datetime_is_taken_as_utc(self):
        self.assertEqual(events.isoformat(datetime(2026, 11, 20, 10, 0, 0)), "2026-11-20T10:00:00Z")

    def test_epoch_seconds(self):
        self.assertEqual(events.isoformat(1795168800), "2026-11-20T10:00:00Z")

    def test_none(self):
        self.assertIsNone(events.isoformat(None))


class EnvelopeTest(unittest.TestCase):
    def test_only_public_fields(self):
        event = FakeEvent("stock.low", {"sku": "A"}, id="e-1")
        event.raw = {"event": "stock.low", "payload": {"sku": "A"}, "source": "inventory"}
        self.assertEqual(json.loads(events.serialize(event)), {
            "id": "e-1", "type": "stock.low", "occurred_at": "2026-11-20T10:00:00Z",
            "data": {"sku": "A"},
        })

    def test_bindings_cover_handled_and_logged(self):
        self.assertIn("order.created", events.BINDINGS)
        self.assertNotIn("order.created", events.HANDLED)
        self.assertEqual(len(events.HANDLED), 6)


if __name__ == "__main__":
    unittest.main()
