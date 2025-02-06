import unittest
from datetime import datetime, timedelta, timezone

from notifications import backoff


class BackoffTest(unittest.TestCase):
    def test_schedule_doubles(self):
        self.assertEqual(backoff.schedule(), [30, 60, 120, 240, 480])

    def test_schedule_with_other_base(self):
        self.assertEqual(backoff.schedule(base=2), [2, 4, 8, 16, 32])

    def test_exhausted_after_six_attempts(self):
        self.assertFalse(backoff.exhausted(5))
        self.assertTrue(backoff.exhausted(6))
        self.assertTrue(backoff.exhausted(7))

    def test_next_attempt_at(self):
        now = datetime(2026, 11, 20, 10, 0, tzinfo=timezone.utc)
        self.assertEqual(backoff.next_attempt_at(now, 1), now + timedelta(seconds=30))
        self.assertEqual(backoff.next_attempt_at(now, 3), now + timedelta(seconds=120))

    def test_no_delay_before_first_attempt(self):
        self.assertEqual(backoff.delay_seconds(0), 0)


if __name__ == "__main__":
    unittest.main()
