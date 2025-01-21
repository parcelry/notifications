import secrets
from urllib.parse import urlparse

from flask import Blueprint, g, jsonify, request

from notifications import events
from notifications.api.common import cursor, json_body, pagination, ts
from notifications.auth import customer_scope, parse_uuid, require_user, required_customer
from notifications.errors import ApiError

bp = Blueprint("webhooks", __name__)

MAX_PER_CUSTOMER = 20
COLUMNS = "id, customer_id, url, event_types, active, created_at"


def serialize(row, secret=None):
    out = {
        "id": str(row["id"]),
        "customer_id": str(row["customer_id"]),
        "url": row["url"],
        "event_types": list(row["event_types"]),
        "active": row["active"],
        "created_at": ts(row["created_at"]),
    }
    if secret is not None:
        out["secret"] = secret
    return out


def new_secret():
    return "whsec_" + secrets.token_hex(24)


def validate_url(url):
    if not isinstance(url, str) or len(url) > 2000:
        raise ApiError(422, "validation_error", "url must be a string")
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ApiError(422, "validation_error", "url must be an absolute http(s) URL")
    return url.strip()


def validate_event_types(value):
    if value is None:
        return ["*"]
    if not isinstance(value, list) or not value:
        raise ApiError(422, "validation_error", "event_types must be a non-empty list")
    for item in value:
        if item != "*" and item not in events.HANDLED:
            raise ApiError(422, "validation_error", "unknown event type: %s" % (item,))
    if "*" in value:
        return ["*"]
    return sorted(set(value))


@bp.route("/v1/webhooks", methods=["GET"])
@require_user
def list_webhooks():
    limit, offset = pagination()
    customer_id = customer_scope(request.args.get("customer_id"))
    where, params = "", []
    if customer_id is not None:
        where, params = "WHERE customer_id = %s", [customer_id]
    with cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM webhook_subscriptions " + where, params)
        total = cur.fetchone()["n"]
        cur.execute(
            "SELECT " + COLUMNS + " FROM webhook_subscriptions " + where +
            " ORDER BY created_at DESC, id LIMIT %s OFFSET %s",
            params + [limit, offset],
        )
        rows = cur.fetchall()
    return jsonify({"items": [serialize(r) for r in rows], "total": total})


@bp.route("/v1/webhooks", methods=["POST"])
@require_user
def create_webhook():
    body = json_body()
    customer_id = required_customer(body.get("customer_id"))
    url = validate_url(body.get("url"))
    event_types = validate_event_types(body.get("event_types"))
    active = body.get("active", True)
    if not isinstance(active, bool):
        raise ApiError(422, "validation_error", "active must be a boolean")

    secret = new_secret()
    with cursor() as cur:
        cur.execute(
            "SELECT count(*) AS n FROM webhook_subscriptions WHERE customer_id = %s",
            (customer_id,),
        )
        if cur.fetchone()["n"] >= MAX_PER_CUSTOMER:
            raise ApiError(409, "too_many_webhooks",
                           "at most %d webhooks per customer" % MAX_PER_CUSTOMER)
        cur.execute(
            "INSERT INTO webhook_subscriptions (customer_id, url, event_types, secret, active) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING " + COLUMNS,
            (customer_id, url, event_types, secret, active),
        )
        row = cur.fetchone()
    # The only time the secret leaves the service.
    return jsonify(serialize(row, secret=secret)), 201


@bp.route("/v1/webhooks/<webhook_id>", methods=["DELETE"])
@require_user
def delete_webhook(webhook_id):
    try:
        webhook_id = parse_uuid(webhook_id, "id")
    except ApiError:
        raise ApiError(404, "not_found", "webhook not found")
    sql = "DELETE FROM webhook_subscriptions WHERE id = %s"
    params = [webhook_id]
    if not g.user.is_staff:
        sql += " AND customer_id = %s"
        params.append(g.user.customer_id)
    with cursor() as cur:
        cur.execute(sql, params)
        if cur.rowcount == 0:
            raise ApiError(404, "not_found", "webhook not found")
    return "", 204
