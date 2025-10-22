ALTER TABLE deliveries ADD COLUMN order_id uuid;

CREATE INDEX deliveries_order_idx ON deliveries (order_id) WHERE order_id IS NOT NULL;

UPDATE deliveries
   SET order_id = (payload::jsonb -> 'data' ->> 'order_id')::uuid
 WHERE order_id IS NULL
   AND payload::jsonb -> 'data' ->> 'order_id' ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$';
