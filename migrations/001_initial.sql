-- Initial schema for the mailer service.

CREATE TABLE templates (
    id          serial PRIMARY KEY,
    event_type  text NOT NULL,
    channel     text NOT NULL DEFAULT 'email',
    subject     text NOT NULL,
    body        text NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT templates_channel_check CHECK (channel IN ('email')),
    CONSTRAINT templates_event_channel_key UNIQUE (event_type, channel)
);

CREATE TABLE deliveries (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    customer_id uuid NOT NULL,
    channel     text NOT NULL DEFAULT 'email',
    event_type  text NOT NULL,
    event_id    text NOT NULL,
    recipient   text NOT NULL DEFAULT '',
    status      text NOT NULL DEFAULT 'pending',
    attempts    integer NOT NULL DEFAULT 0,
    last_error  text,
    created_at  timestamptz NOT NULL DEFAULT now(),
    sent_at     timestamptz,
    CONSTRAINT deliveries_channel_check CHECK (channel IN ('email')),
    CONSTRAINT deliveries_status_check CHECK (status IN ('pending', 'sent', 'failed'))
);

CREATE INDEX deliveries_customer_created_idx ON deliveries (customer_id, created_at DESC);

CREATE TABLE processed_events (
    event_id     text PRIMARY KEY,
    processed_at timestamptz NOT NULL DEFAULT now()
);
