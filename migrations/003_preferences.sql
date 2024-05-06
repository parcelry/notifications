CREATE TABLE preferences (
    customer_id   uuid PRIMARY KEY,
    email_enabled boolean NOT NULL DEFAULT true,
    events        jsonb NOT NULL DEFAULT '{}'::jsonb,
    locale        text NOT NULL DEFAULT 'en',
    updated_at    timestamptz NOT NULL DEFAULT now()
);
