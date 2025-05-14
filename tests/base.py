"""Shared plumbing for the tests that need a real Postgres.

Point DB_* at a throwaway database; everything in it is dropped.
"""
import os
import time
import unittest

import jwt
import psycopg2
import psycopg2.extras

from notifications import db, migrate
from notifications.config import Config

os.environ.setdefault("DB_HOST", "localhost")
os.environ.setdefault("DB_PORT", "15732")
os.environ.setdefault("DB_NAME", "notifications_test")
os.environ.setdefault("DB_USER", "notifications")
os.environ.setdefault("DB_PASSWORD", "dev-only-change-me")
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-not-used-anywhere-else")

_migrated = False
_templates = None


def test_config():
    return Config()


def mint_token(role="merchant_admin", customer_id=None, secret=None, iss="parcelry-core",
               ttl=3600, **extra):
    now = int(time.time())
    claims = {
        "sub": "11111111-2222-4333-8444-555555555555",
        "email": "user@acme.example",
        "customer_id": customer_id,
        "role": role,
        "iat": now,
        "exp": now + ttl,
        "iss": iss,
    }
    claims.update(extra)
    return jwt.encode(claims, secret or os.environ["JWT_SECRET"], algorithm="HS256")


class DatabaseTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global _migrated, _templates
        cls.config = test_config()
        if not _migrated:
            conn = db.connect(cls.config)
            with conn.cursor() as cur:
                cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
            conn.commit()
            conn.close()
            migrate.run(cls.config)
            _migrated = True
        cls.conn = db.connect(cls.config)
        cls.conn.autocommit = True
        if _templates is None:
            _templates = cls.query("SELECT event_type, channel, subject, body FROM templates")

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def setUp(self):
        self.execute("TRUNCATE deliveries, processed_events, webhook_subscriptions, preferences")
        self.execute("DELETE FROM templates")
        for row in _templates:
            self.execute(
                "INSERT INTO templates (event_type, channel, subject, body) VALUES (%s, %s, %s, %s)",
                (row["event_type"], row["channel"], row["subject"], row["body"]))

    @classmethod
    def query(cls, sql, params=None):
        with cls.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(sql, params)
            return [dict(r) for r in cur.fetchall()]

    @classmethod
    def execute(cls, sql, params=None):
        with cls.conn.cursor() as cur:
            cur.execute(sql, params)

    def deliveries(self, **where):
        sql = "SELECT * FROM deliveries"
        if where:
            sql += " WHERE " + " AND ".join("%s = %%s" % k for k in where)
        return self.query(sql + " ORDER BY created_at, channel, recipient_key", list(where.values()))


class ApiTestCase(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        from notifications.app import create_app
        self.app = create_app(self.config)
        self.client = self.app.test_client()

    def auth(self, role="merchant_admin", customer_id=None, **kwargs):
        from tests.fakes import CUSTOMER_ID
        if role != "staff" and customer_id is None:
            customer_id = CUSTOMER_ID
        return {"Authorization": "Bearer " + mint_token(role, customer_id, **kwargs)}

    def staff(self):
        return self.auth("staff")
