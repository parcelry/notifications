"""User JWTs issued by core-api, verified locally."""
import functools
import uuid

import jwt
from flask import current_app, g, request

from notifications.errors import ApiError

ISSUER = "parcelry-core"
STAFF = "staff"
ROLES = (STAFF, "merchant_admin", "merchant_user")


class User:
    def __init__(self, claims):
        self.id = claims.get("sub")
        self.email = claims.get("email")
        self.role = claims.get("role")
        self.customer_id = claims.get("customer_id")

    @property
    def is_staff(self):
        return self.role == STAFF


def decode_token(token, secret):
    return jwt.decode(
        token,
        secret,
        algorithms=["HS256"],
        issuer=ISSUER,
        options={"require": ["exp", "iss", "sub"]},
    )


def _authenticate():
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise ApiError(401, "unauthorized", "missing bearer token")
    secret = current_app.config["JWT_SECRET"]
    if not secret:
        raise ApiError(401, "unauthorized", "invalid token")
    try:
        claims = decode_token(token.strip(), secret)
    except jwt.ExpiredSignatureError:
        raise ApiError(401, "token_expired", "token has expired")
    except jwt.InvalidTokenError:
        raise ApiError(401, "unauthorized", "invalid token")

    user = User(claims)
    if user.role not in ROLES:
        raise ApiError(403, "forbidden", "unknown role")
    if not user.is_staff:
        try:
            user.customer_id = str(uuid.UUID(str(user.customer_id)))
        except ValueError:
            raise ApiError(403, "forbidden", "token is not bound to a customer")
    return user


def require_user(view):
    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        g.user = _authenticate()
        return view(*args, **kwargs)
    return wrapper


def require_staff(view):
    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        g.user = _authenticate()
        if not g.user.is_staff:
            raise ApiError(403, "forbidden", "staff only")
        return view(*args, **kwargs)
    return wrapper


def parse_uuid(value, field):
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        raise ApiError(422, "validation_error", "%s must be a UUID" % field)


def customer_scope(requested=None):
    """The customer the current request is limited to.

    Merchants are pinned to their own customer. Staff get whatever they
    asked for, None meaning all customers.
    """
    user = g.user
    if requested in (None, ""):
        requested = None
    else:
        requested = parse_uuid(requested, "customer_id")
    if user.is_staff:
        return requested
    if requested is not None and requested != user.customer_id:
        raise ApiError(403, "forbidden", "not your customer")
    return user.customer_id


def required_customer(requested=None):
    """Like customer_scope, for endpoints that act on exactly one customer."""
    customer_id = customer_scope(requested)
    if customer_id is None:
        raise ApiError(400, "customer_id_required", "staff must pass customer_id")
    return customer_id
