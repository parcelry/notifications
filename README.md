# mailer

> The repository is called `notifications` these days; the service still
> answers to "mailer" in a few places (queue name, logger names, dashboards).

Sends the outbound notifications of the Parcelry platform:

- e-mail to a customer's contact address (and to the consignee for
  shipped / delivered),
- signed webhook calls to the URLs a customer has subscribed.

It consumes platform events from RabbitMQ and exposes a small HTTP API for
webhook subscriptions, the delivery log, templates and preferences.

## Layout

```
notifications/        application package
  app.py              Flask app (gunicorn entry point)
  api/                HTTP endpoints
  worker.py           consumer + retry job
  dispatch.py         event -> deliveries
  deliver.py          one send attempt (mail or webhook)
  migrate.py          migration runner
migrations/           NNN_*.sql, applied in order
tests/
```

## Running

One image, three commands:

| what    | command                                             |
|---------|-----------------------------------------------------|
| api     | `gunicorn -b 0.0.0.0:8085 notifications.app:app`    |
| worker  | `python -m notifications.worker`                    |
| migrate | `python -m notifications.migrate`                   |

`migrate` applies every file in `migrations/` that is not yet listed in the
`schema_migrations` table. Files are never edited after they are merged;
add a new one.

## Configuration

| variable                  | default                                  | notes |
|---------------------------|------------------------------------------|-------|
| `DB_HOST`                 | `localhost`                              | |
| `DB_PORT`                 | `5432`                                   | |
| `DB_NAME`                 | `notifications`                          | |
| `DB_USER`                 | `notifications`                          | |
| `DB_PASSWORD`             |                                          | |
| `AMQP_URL`                | `amqp://guest:guest@localhost:5672/%2F`  | worker only |
| `JWT_SECRET`              |                                          | same secret core-api signs user tokens with |
| `INTERNAL_API_TOKEN`      |                                          | sent to core-api as `X-Internal-Token` |
| `CORE_API_URL`            | `http://core-api:8000`                   | |
| `SENDGRID_API_KEY`        |                                          | API key for outbound mail |
| `MAIL_FROM`               | `Parcelry <no-reply@parcelry.example>`   | |
| `SMTP_HOST`               | `localhost`                              | |
| `SMTP_PORT`               | `1025`                                   | |
| `WEBHOOK_TIMEOUT_SECONDS` | `5`                                      | per webhook request |
| `LOG_LEVEL`               | `INFO`                                   | |

## Events

Queue `mailer.events` on the `parcelry.events` exchange.

| event                | e-mail to              | webhook |
|----------------------|------------------------|---------|
| `order.confirmed`    | contact                | yes     |
| `order.cancelled`    | contact                | yes     |
| `shipment.shipped`   | contact, consignee     | yes     |
| `shipment.delivered` | contact, consignee     | yes     |
| `shipment.exception` | contact                | yes     |
| `stock.low`          | contact                | yes     |
| `order.created`      | – (logged)             | no      |

The contact address comes from core-api (`GET /internal/customers/{id}`),
the consignee address from the order's `ship_to.email`. Lookups are cached
for a minute. When core-api cannot be reached the delivery is stored as
`pending` and sent later by the retry job.

Every (event id, channel, recipient) is recorded in `processed_events`, so
a redelivered event does not notify anyone twice.

## Webhooks

`POST` with a JSON body:

```json
{"id": "…", "type": "shipment.shipped", "occurred_at": "2026-01-12T09:30:00Z", "data": {}}
```

Headers:

- `X-Parcelry-Event`: the event type
- `X-Parcelry-Delivery`: id of the delivery (stable across retries)
- `X-Parcelry-Signature`: `sha256=` + hex HMAC-SHA256 of the raw body, keyed
  with the subscription secret

Any 2xx answer counts as delivered. Everything else, and no answer within
`WEBHOOK_TIMEOUT_SECONDS`, is retried: 30 s, 1 min, 2 min, 4 min and 8 min
after the previous attempt. After the sixth failed attempt the delivery is
marked `dead`; `POST /v1/deliveries/{id}/retry` queues it again.

The secret is generated here and shown once, in the response to
`POST /v1/webhooks`.

## API

All `/v1` endpoints take the user JWT issued by core-api
(`Authorization: Bearer …`). Merchant users are limited to their own
customer; staff see everything and pass `customer_id` where an endpoint acts
on a single customer.

```
GET    /v1/webhooks
POST   /v1/webhooks                 {url, event_types?, customer_id? (staff)}
DELETE /v1/webhooks/{id}
GET    /v1/deliveries               ?channel=&status=&order_id=&limit=&offset=
POST   /v1/deliveries/{id}/retry
GET    /v1/templates
PUT    /v1/templates/{event_type}   {subject, body}   (staff)
GET    /v1/preferences
PUT    /v1/preferences              {email_enabled, events: {<type>: bool}}
GET    /healthz
GET    /readyz
```

### Templates

Jinja2, rendered in a sandbox. Available in a template:

| name             | |
|------------------|-|
| `data`           | the event's `data` |
| `customer`       | customer as returned by core-api |
| `order`          | order from core-api for shipment events, otherwise empty |
| `recipient_name` | customer name, or the consignee's name on their copy |
| `event_type`, `occurred_at` | |

`{{ amount_cents | money }}` formats integer cents (`25900` → `259.00`).

## Development

```
python3.11 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt

docker run -d --name pcl-notif-test-pg -p 15732:5432 \
  -e POSTGRES_USER=notifications -e POSTGRES_PASSWORD=dev-only-change-me \
  -e POSTGRES_DB=notifications_test postgres:16

flake8 .
pytest
```

The tests drop and recreate the schema of the database `DB_*` points at
(defaults match the container above).
