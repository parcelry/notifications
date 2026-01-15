from flask import Blueprint, jsonify

from notifications import events, templating
from notifications.api.common import cursor, json_body, ts
from notifications.auth import require_staff, require_user
from notifications.errors import ApiError

bp = Blueprint("templates", __name__)

MAX_SUBJECT = 300
MAX_BODY = 20000


def serialize(row):
    return {
        "event_type": row["event_type"],
        "channel": row["channel"],
        "subject": row["subject"],
        "body": row["body"],
        "updated_at": ts(row["updated_at"]),
    }


@bp.route("/v1/templates", methods=["GET"])
@require_user
def list_templates():
    with cursor() as cur:
        cur.execute(
            "SELECT event_type, channel, subject, body, updated_at FROM templates "
            "WHERE channel = 'email' ORDER BY event_type"
        )
        rows = cur.fetchall()
    return jsonify({"items": [serialize(r) for r in rows], "total": len(rows)})


@bp.route("/v1/templates/<event_type>", methods=["PUT"])
@require_staff
def put_template(event_type):
    if event_type not in events.HANDLED:
        raise ApiError(404, "not_found", "no template for event type %s" % event_type)
    body = json_body()
    subject, text = body.get("subject"), body.get("body")
    if not isinstance(subject, str) or not subject.strip():
        raise ApiError(422, "validation_error", "subject is required")
    if not isinstance(text, str) or not text.strip():
        raise ApiError(422, "validation_error", "body is required")
    if len(subject) > MAX_SUBJECT or len(text) > MAX_BODY:
        raise ApiError(422, "validation_error", "template is too long")
    for field, source in (("subject", subject), ("body", text)):
        try:
            templating.validate(source)
        except templating.RenderError as exc:
            raise ApiError(422, "invalid_template", "%s: %s" % (field, exc))

    with cursor() as cur:
        cur.execute(
            """
            INSERT INTO templates (event_type, channel, subject, body)
            VALUES (%s, 'email', %s, %s)
            ON CONFLICT (event_type, channel)
            DO UPDATE SET subject = EXCLUDED.subject, body = EXCLUDED.body, updated_at = now()
            RETURNING event_type, channel, subject, body, updated_at
            """,
            (event_type, subject, text),
        )
        row = cur.fetchone()
    return jsonify(serialize(row))
