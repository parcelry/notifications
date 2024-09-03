from flask import Blueprint, current_app, jsonify

from notifications.api.common import cursor
from notifications.errors import error_response

bp = Blueprint("health", __name__)


@bp.route("/healthz")
def healthz():
    return jsonify({"status": "ok"})


@bp.route("/readyz")
def readyz():
    try:
        with cursor() as cur:
            cur.execute("SELECT 1")
    except Exception as exc:
        current_app.logger.warning("readiness check failed: %s", exc)
        return error_response(503, "not_ready", "database unreachable")
    return jsonify({"status": "ok"})
