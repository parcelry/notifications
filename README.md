# mailer

Sends transactional e-mail for the Parcelry platform. Consumes order events
from RabbitMQ (queue `mailer.events`) and mails the customer's contact
address over SMTP.

## Running

```
python -m mailer.migrate
python -m mailer.worker
```

## Configuration

| variable             | default                                  | notes |
|----------------------|------------------------------------------|-------|
| `DB_HOST`            | `localhost`                              | |
| `DB_PORT`            | `5432`                                   | |
| `DB_NAME`            | `mailer`                                 | |
| `DB_USER`            | `mailer`                                 | |
| `DB_PASSWORD`        |                                          | |
| `AMQP_URL`           | `amqp://guest:guest@localhost:5672/%2F`  | |
| `INTERNAL_API_TOKEN` |                                          | sent to core-api as `X-Internal-Token` |
| `CORE_API_URL`       | `http://core-api:8000`                   | |
| `SENDGRID_API_KEY`   |                                          | API key for outbound mail |
| `MAIL_FROM`          | `Parcelry <no-reply@parcelry.example>`   | |
| `SMTP_HOST`          | `localhost`                              | |
| `SMTP_PORT`          | `1025`                                   | |
| `LOG_LEVEL`          | `INFO`                                   | |

## Migrations

`python -m mailer.migrate` applies every file in `migrations/` that is not
yet listed in the `schema_migrations` table. Files are never edited after
they are merged; add a new one.
