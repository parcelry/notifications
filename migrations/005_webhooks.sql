CREATE TABLE webhook_subscriptions (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    customer_id uuid NOT NULL,
    url         text NOT NULL,
    event_types text[] NOT NULL DEFAULT ARRAY['*'],
    secret      text NOT NULL,
    active      boolean NOT NULL DEFAULT true,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX webhook_subscriptions_customer_idx ON webhook_subscriptions (customer_id);

ALTER TABLE deliveries DROP CONSTRAINT deliveries_channel_check;
ALTER TABLE deliveries ADD CONSTRAINT deliveries_channel_check CHECK (channel IN ('email', 'sms', 'webhook'));

ALTER TABLE deliveries
    ADD COLUMN subscription_id uuid REFERENCES webhook_subscriptions (id) ON DELETE SET NULL,
    ADD COLUMN payload text NOT NULL DEFAULT '{}';
