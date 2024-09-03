from contextlib import contextmanager

import psycopg2.extras
from flask import current_app, g, request

from notifications import db
from notifications.errors import ApiError
from notifications.events import isoformat

DEFAULT_LIMIT = 50
MAX_LIMIT = 200


def connection():
    """One connection per request, opened on first use."""
    if "db_conn" not in g:
        g.db_conn = db.connect(current_app.config["SETTINGS"])
    return g.db_conn


def close_connection(exc=None):
    conn = g.pop("db_conn", None)
    if conn is not None:
        conn.close()


@contextmanager
def cursor():
    conn = connection()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        yield cur
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        cur.close()


def pagination():
    try:
        limit = int(request.args.get("limit", DEFAULT_LIMIT))
        offset = int(request.args.get("offset", 0))
    except ValueError:
        raise ApiError(400, "invalid_pagination", "limit and offset must be integers")
    if limit < 1 or offset < 0:
        raise ApiError(400, "invalid_pagination", "limit must be >= 1 and offset >= 0")
    return min(limit, MAX_LIMIT), offset


def json_body():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ApiError(400, "invalid_json", "request body must be a JSON object")
    return body


def ts(value):
    return isoformat(value)
