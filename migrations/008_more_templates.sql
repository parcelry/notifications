INSERT INTO templates (event_type, channel, subject, body) VALUES
('shipment.exception', 'email',
 $tpl$Delivery problem with order {{ order.order_number if order else data.order_id }}$tpl$,
 $tpl$Hello {{ recipient_name }},

There is a problem with the shipment for order {{ order.order_number if order else data.order_id }}.

{{ data.message }} (code: {{ data.code }})

Our operations team has been informed. You do not need to do anything right now.

-- Parcelry
$tpl$),
('stock.low', 'email',
 $tpl$Low stock: {{ data.sku }} in {{ data.warehouse_code }}$tpl$,
 $tpl$Hello {{ recipient_name }},

Stock for {{ data.sku }} in warehouse {{ data.warehouse_code }} is running low.

Available: {{ data.available }}
Reorder point: {{ data.reorder_point }}

-- Parcelry
$tpl$)
ON CONFLICT (event_type, channel) DO NOTHING;
