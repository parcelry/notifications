"""Apply SQL files from migrations/ in filename order.

    python -m notifications.migrate
"""
import logging
import os
import sys

from notifications import db
from notifications.config import Config

log = logging.getLogger("mailer.migrate")

MIGRATIONS_DIR = os.environ.get(
    "MIGRATIONS_DIR",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "migrations"),
)

# Arbitrary constant, only has to be the same in every instance.
LOCK_KEY = 77140931


def pending(cur, directory):
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            filename   text PRIMARY KEY,
            applied_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    cur.execute("SELECT filename FROM schema_migrations")
    applied = {row[0] for row in cur.fetchall()}
    files = sorted(f for f in os.listdir(directory) if f.endswith(".sql"))
    return [f for f in files if f not in applied]


def run(config, directory=MIGRATIONS_DIR):
    conn = db.connect(config)
    applied = []
    try:
        with conn.cursor() as cur:
            # Both deployments run migrate on start-up; make them queue up.
            cur.execute("SELECT pg_advisory_lock(%s)", (LOCK_KEY,))
            conn.commit()
            try:
                for filename in pending(cur, directory):
                    with open(os.path.join(directory, filename), encoding="utf-8") as fh:
                        sql = fh.read()
                    log.info("applying %s", filename)
                    cur.execute(sql)
                    cur.execute("INSERT INTO schema_migrations (filename) VALUES (%s)", (filename,))
                    conn.commit()
                    applied.append(filename)
            finally:
                conn.rollback()
                cur.execute("SELECT pg_advisory_unlock(%s)", (LOCK_KEY,))
                conn.commit()
    finally:
        conn.close()
    return applied


def main():
    config = Config()
    logging.basicConfig(level=config.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    applied = run(config)
    log.info("%d migration(s) applied", len(applied))
    return 0


if __name__ == "__main__":
    sys.exit(main())
