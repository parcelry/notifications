from flask import Blueprint, g, jsonify, request

from notifications.api.common import cursor, pagination, ts
from notifications.auth import customer_scope, parse_uuid, require_user
from notifications.errors import ApiError

bp = Blueprint("deliveries", __name__)

# sms is in the schema but nothing is sent on it
CHANNELS = ("email", "webhook")
STATUSES = ("pending", "sent", "failed", "dead")

COLUMNS = ("id, customer_id, channel, event_type, event_id, order_id, recipient, status, "
           "attempts, last_error, created_at, sent_at")


def serialize(row):
    return {
        "id": str(row["id"]),
        "customer_id": str(row["customer_id"]),
        "channel": row["channel"],
        "event_type": row["event_type"],
        "event_id": row["event_id"],
        "order_id": str(row["order_id"]) if row["order_id"] else None,
        "recipient": row["recipient"],
        "status": row["status"],
        "attempts": row["attempts"],
        "last_error": row["last_error"],
        "created_at": ts(row["created_at"]),
        "sent_at": ts(row["sent_at"]),
    }


@bp.route("/v1/deliveries", methods=["GET"])
@require_user
def list_deliveries():
    limit, offset = pagination()
    clauses, params = [], []

    customer_id = customer_scope(request.args.get("customer_id"))
    if customer_id is not None:
        clauses.append("customer_id = %s")
        params.append(customer_id)

    channel = request.args.get("channel")
    if channel:
        if channel not in CHANNELS:
            raise ApiError(400, "invalid_filter", "channel must be one of: " + ", ".join(CHANNELS))
        clauses.append("channel = %s")
        params.append(channel)

    status = request.args.get("status")
    if status:
        if status not in STATUSES:
            raise ApiError(400, "invalid_filter", "status must be one of: " + ", ".join(STATUSES))
        clauses.append("status = %s")
        params.append(status)

    order_id = request.args.get("order_id")
    if order_id:
        try:
            order_id = parse_uuid(order_id, "order_id")
        except ApiError:
            raise ApiError(400, "invalid_filter", "order_id must be a UUID")
        clauses.append("order_id = %s")
        params.append(order_id)

    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    with cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM deliveries" + where, params)
        total = cur.fetchone()["n"]
        cur.execute(
            "SELECT " + COLUMNS + " FROM deliveries" + where +
            " ORDER BY created_at DESC, id LIMIT %s OFFSET %s",
            params + [limit, offset],
        )
        rows = cur.fetchall()
    return jsonify({"items": [serialize(r) for r in rows], "total": total})


@bp.route("/v1/deliveries/<delivery_id>/retry", methods=["POST"])
@require_user
def retry_delivery(delivery_id):
    try:
        delivery_id = parse_uuid(delivery_id, "id")
    except ApiError:
        raise ApiError(404, "not_found", "delivery not found")

    sql = "SELECT " + COLUMNS + " FROM deliveries WHERE id = %s"
    params = [delivery_id]
    if not g.user.is_staff:
        sql += " AND customer_id = %s"
        params.append(g.user.customer_id)

    with cursor() as cur:
        cur.execute(sql + " FOR UPDATE", params)
        row = cur.fetchone()
        if row is None:
            raise ApiError(404, "not_found", "delivery not found")
        if row["status"] == "sent":
            raise ApiError(409, "already_sent", "delivery was already sent")
        # Only queues it: the worker's retry job does the sending.
        cur.execute(
            "UPDATE deliveries SET status = 'pending', next_attempt_at = now() "
            "WHERE id = %s RETURNING " + COLUMNS,
            (delivery_id,),
        )
        row = cur.fetchone()
    return jsonify(serialize(row)), 202
