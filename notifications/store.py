"""SQL used by the worker (consumer and retry job)."""
from contextlib import contextmanager

DEFAULT_PREFERENCES = {"email_enabled": True, "events": {}}


class Store:
    def __init__(self, database):
        self.db = database
        self._cur = None

    @contextmanager
    def transaction(self):
        """Group several calls into one transaction. Not re-entrant."""
        if self._cur is not None:
            raise RuntimeError("transaction already open")
        with self.db.transaction() as cur:
            self._cur = cur
            try:
                yield self
            finally:
                self._cur = None

    @contextmanager
    def _cursor(self):
        if self._cur is not None:
            yield self._cur
        else:
            with self.db.transaction() as cur:
                yield cur

    # -- lookups ---------------------------------------------------------

    def get_preferences(self, customer_id):
        with self._cursor() as cur:
            cur.execute(
                "SELECT email_enabled, events FROM preferences WHERE customer_id = %s",
                (customer_id,),
            )
            row = cur.fetchone()
        if row is None:
            return dict(DEFAULT_PREFERENCES)
        return {"email_enabled": row["email_enabled"], "events": row["events"] or {}}

    def matching_subscriptions(self, customer_id, event_type):
        with self._cursor() as cur:
            cur.execute(
                """
                SELECT id, customer_id, url, event_types
                  FROM webhook_subscriptions
                 WHERE customer_id = %s
                   AND active
                   AND (event_types @> ARRAY[%s] OR event_types @> ARRAY['*'])
                 ORDER BY created_at
                """,
                (customer_id, event_type),
            )
            return [dict(r) for r in cur.fetchall()]

    def get_subscription(self, subscription_id):
        with self._cursor() as cur:
            cur.execute(
                "SELECT id, url, secret, active FROM webhook_subscriptions WHERE id = %s",
                (subscription_id,),
            )
            row = cur.fetchone()
        return dict(row) if row else None

    def get_template(self, event_type, channel="email"):
        with self._cursor() as cur:
            cur.execute(
                "SELECT subject, body FROM templates WHERE event_type = %s AND channel = %s",
                (event_type, channel),
            )
            row = cur.fetchone()
        return dict(row) if row else None

    # -- deliveries ------------------------------------------------------

    def create_delivery(self, event_id, event_type, customer_id, channel, recipient_key,
                        payload, recipient="", order_id=None, subscription_id=None):
        """Insert a pending delivery unless this (event, channel, recipient)
        was recorded before. Returns the new id, or None for a duplicate."""
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO processed_events (event_id, channel, recipient)
                VALUES (%s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (event_id, channel, recipient_key),
            )
            if cur.rowcount == 0:
                return None
            cur.execute(
                """
                INSERT INTO deliveries
                    (customer_id, channel, event_type, event_id, order_id, recipient,
                     recipient_key, subscription_id, payload)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (customer_id, channel, event_type, event_id, order_id, recipient,
                 recipient_key, subscription_id, payload),
            )
            return cur.fetchone()["id"]

    def claim(self, delivery_id):
        """Lock an unfinished delivery for the rest of the transaction.

        Returns None when it is finished, gone, or another thread or
        instance is working on it right now.
        """
        with self._cursor() as cur:
            cur.execute(
                """
                SELECT id, customer_id, channel, event_type, event_id, order_id, recipient,
                       recipient_key, subscription_id, payload, status, attempts
                  FROM deliveries
                 WHERE id = %s AND status IN ('pending', 'failed')
                   FOR UPDATE SKIP LOCKED
                """,
                (delivery_id,),
            )
            row = cur.fetchone()
        return dict(row) if row else None

    def due(self, limit=50):
        with self._cursor() as cur:
            cur.execute(
                """
                SELECT id FROM deliveries
                 WHERE status IN ('pending', 'failed') AND next_attempt_at <= now()
                 ORDER BY next_attempt_at
                 LIMIT %s
                """,
                (limit,),
            )
            return [r["id"] for r in cur.fetchall()]

    def mark_sent(self, delivery_id, recipient, attempts):
        with self._cursor() as cur:
            cur.execute(
                """
                UPDATE deliveries
                   SET status = 'sent', recipient = %s, attempts = %s, last_error = NULL,
                       sent_at = now()
                 WHERE id = %s
                """,
                (recipient, attempts, delivery_id),
            )

    def mark_failed(self, delivery_id, status, attempts, error, next_attempt_at, recipient=None):
        with self._cursor() as cur:
            cur.execute(
                """
                UPDATE deliveries
                   SET status = %s, attempts = %s, last_error = %s,
                       next_attempt_at = COALESCE(%s, next_attempt_at),
                       recipient = COALESCE(%s, recipient)
                 WHERE id = %s
                """,
                (status, attempts, error, next_attempt_at, recipient, delivery_id),
            )

    def defer(self, delivery_id, error, next_attempt_at):
        """Keep the delivery pending without counting an attempt."""
        with self._cursor() as cur:
            cur.execute(
                """
                UPDATE deliveries
                   SET status = 'pending', last_error = %s, next_attempt_at = %s
                 WHERE id = %s
                """,
                (error, next_attempt_at, delivery_id),
            )

    def discard(self, delivery_id):
        with self._cursor() as cur:
            cur.execute("DELETE FROM deliveries WHERE id = %s", (delivery_id,))
