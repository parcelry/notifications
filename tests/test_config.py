import os
import unittest
from unittest import mock

from notifications.config import Config


class ConfigTest(unittest.TestCase):
    def test_log_level_is_normalised(self):
        with mock.patch.dict(os.environ, {"LOG_LEVEL": "info"}):
            self.assertEqual(Config().log_level, "INFO")

    def test_log_level_default(self):
        env = {k: v for k, v in os.environ.items() if k != "LOG_LEVEL"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(Config().log_level, "INFO")
