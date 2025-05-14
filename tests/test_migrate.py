from notifications import events, migrate
from tests.base import DatabaseTestCase


class MigrateTest(DatabaseTestCase):
    def test_second_run_applies_nothing(self):
        self.assertEqual(migrate.run(self.config), [])

    def test_every_file_is_recorded(self):
        import os
        files = sorted(f for f in os.listdir(migrate.MIGRATIONS_DIR) if f.endswith(".sql"))
        rows = self.query("SELECT filename FROM schema_migrations ORDER BY filename")
        self.assertEqual([r["filename"] for r in rows], files)

    def test_default_template_for_every_handled_event(self):
        rows = self.query("SELECT event_type FROM templates WHERE channel = 'email'")
        self.assertEqual(sorted(r["event_type"] for r in rows), sorted(events.HANDLED))
