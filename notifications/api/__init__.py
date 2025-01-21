from notifications.api import deliveries, health, preferences, templates, webhooks

BLUEPRINTS = (health.bp, webhooks.bp, deliveries.bp, templates.bp, preferences.bp)
