import logging
from contextlib import contextmanager

import psycopg2
import psycopg2.extras

log = logging.getLogger("mailer.db")

psycopg2.extras.register_uuid()


def connect(config):
    conn = psycopg2.connect(connect_timeout=5, application_name="notifications", **config.db_params)
    conn.autocommit = False
    return conn


class Database:
    """A single connection that is re-opened when it has gone away.

    Not thread safe: the consumer and the retry job each own one.
    """

    def __init__(self, config):
        self._config = config
        self._conn = None

    def connection(self):
        if self._conn is None or self._conn.closed:
            self._conn = connect(self._config)
        return self._conn

    @contextmanager
    def transaction(self):
        conn = self.connection()
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        try:
            yield cur
            conn.commit()
        except BaseException:
            self._rollback(conn)
            raise
        finally:
            cur.close()

    def _rollback(self, conn):
        try:
            conn.rollback()
        except psycopg2.Error:
            log.warning("rollback failed, dropping connection")
            self.close()

    def close(self):
        if self._conn is not None:
            try:
                self._conn.close()
            except psycopg2.Error:
                pass
            self._conn = None
