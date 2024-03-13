INSERT INTO templates (event_type, channel, subject, body) VALUES
('order.confirmed', 'email',
 $tpl$Order {{ data.order_number }} confirmed$tpl$,
 $tpl$Hello {{ recipient_name }},

Order {{ data.order_number }} has been confirmed and is being prepared in our {{ data.warehouse_code }} warehouse.

{% for line in data.lines -%}
  {{ line.quantity }} x {{ line.sku }}
{% endfor %}
Total: {{ data.total_cents | money }} {{ data.currency }}
Shipping to: {{ data.ship_to.name }}, {{ data.ship_to.city }} ({{ data.ship_to.country }})

-- Parcelry
$tpl$),
('order.cancelled', 'email',
 $tpl$Order {{ data.order_number }} cancelled$tpl$,
 $tpl$Hello {{ recipient_name }},

Order {{ data.order_number }} has been cancelled.
{% if data.reason %}
Reason: {{ data.reason }}
{% endif %}
-- Parcelry
$tpl$),
('shipment.shipped', 'email',
 $tpl$Your order {{ order.order_number if order else data.order_id }} is on its way$tpl$,
 $tpl$Hello {{ recipient_name }},

Order {{ order.order_number if order else data.order_id }} has shipped with {{ data.carrier }} ({{ data.service }}).

Tracking number: {{ data.tracking_number }}
{% if data.tracking_url -%}
Track it here: {{ data.tracking_url }}
{% endif %}
-- Parcelry
$tpl$),
('shipment.delivered', 'email',
 $tpl$Your order {{ order.order_number if order else data.order_id }} has been delivered$tpl$,
 $tpl$Hello {{ recipient_name }},

Order {{ order.order_number if order else data.order_id }} was delivered on {{ data.delivered_at }}.

Tracking number: {{ data.tracking_number }}

-- Parcelry
$tpl$);
