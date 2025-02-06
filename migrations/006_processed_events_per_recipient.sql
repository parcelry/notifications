-- One event fans out to several notifications now, so "seen this event id"
-- is not enough to make redeliveries safe.

ALTER TABLE processed_events
    ADD COLUMN channel   text NOT NULL DEFAULT 'email',
    ADD COLUMN recipient text NOT NULL DEFAULT 'contact';

ALTER TABLE processed_events DROP CONSTRAINT processed_events_pkey;
ALTER TABLE processed_events ADD PRIMARY KEY (event_id, channel, recipient);

ALTER TABLE deliveries ADD COLUMN recipient_key text NOT NULL DEFAULT 'contact';
