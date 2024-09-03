from flask import Blueprint, jsonify, request
from psycopg2.extras import Json

from notifications import events
from notifications.api.common import cursor, json_body, ts
from notifications.auth import require_user, required_customer
from notifications.errors import ApiError

bp = Blueprint("preferences", __name__)


def serialize(customer_id, row):
    stored = (row["events"] or {}) if row else {}
    return {
        "customer_id": customer_id,
        "email_enabled": row["email_enabled"] if row else True,
        # every known event type is listed, enabled unless switched off
        "events": {t: stored.get(t, True) is not False for t in events.HANDLED},
        "updated_at": ts(row["updated_at"]) if row else None,
    }


@bp.route("/v1/preferences", methods=["GET"])
@require_user
def get_preferences():
    customer_id = required_customer(request.args.get("customer_id"))
    with cursor() as cur:
        cur.execute(
            "SELECT email_enabled, events, updated_at FROM preferences WHERE customer_id = %s",
            (customer_id,),
        )
        row = cur.fetchone()
    return jsonify(serialize(customer_id, row))


@bp.route("/v1/preferences", methods=["PUT"])
@require_user
def put_preferences():
    body = json_body()
    customer_id = required_customer(request.args.get("customer_id") or body.get("customer_id"))

    email_enabled = body.get("email_enabled", True)
    if not isinstance(email_enabled, bool):
        raise ApiError(422, "validation_error", "email_enabled must be a boolean")
    toggles = body.get("events", {})
    if not isinstance(toggles, dict):
        raise ApiError(422, "validation_error", "events must be an object")
    for event_type, enabled in toggles.items():
        if event_type not in events.HANDLED:
            raise ApiError(422, "validation_error", "unknown event type: %s" % event_type)
        if not isinstance(enabled, bool):
            raise ApiError(422, "validation_error", "events.%s must be a boolean" % event_type)

    with cursor() as cur:
        cur.execute(
            """
            INSERT INTO preferences (customer_id, email_enabled, events)
            VALUES (%s, %s, %s)
            ON CONFLICT (customer_id)
            DO UPDATE SET email_enabled = EXCLUDED.email_enabled, events = EXCLUDED.events,
                          updated_at = now()
            RETURNING email_enabled, events, updated_at
            """,
            (customer_id, email_enabled, Json(toggles)),
        )
        row = cur.fetchone()
    return jsonify(serialize(customer_id, row))
