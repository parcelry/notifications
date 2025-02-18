"""Worker process: event consumer plus the retry job.

    python -m notifications.worker
"""
import logging
import signal
import sys

from parcelry_common import logging as common_logging
from parcelry_common.events import Consumer

from notifications import events
from notifications.config import Config
from notifications.core import CoreDirectory, build_client
from notifications.db import Database
from notifications.deliver import Deliverer
from notifications.dispatch import Dispatcher
from notifications.mailer import SmtpMailer
from notifications.retry import RetryJob
from notifications.store import Store
from notifications.webhooks import WebhookSender

log = logging.getLogger("mailer.worker")

# Kept from when this service was the mailer; renaming a queue means
# draining it first, which nobody has needed badly enough.
QUEUE = "mailer.events"


def build_deliverer(config, core):
    """Own DB connection per caller: one for the consumer thread, one for
    the retry thread."""
    store = Store(Database(config))
    deliverer = Deliverer(
        store=store,
        core=core,
        mailer=SmtpMailer(config.smtp_host, config.smtp_port, config.mail_from),
        webhook_sender=WebhookSender(timeout=config.webhook_timeout),
        retry_base_seconds=config.retry_base_seconds,
    )
    return store, deliverer


def main():
    config = Config()
    common_logging.setup(config.log_level)

    core = CoreDirectory(build_client(config), ttl=config.core_cache_seconds)

    retry_store, retry_deliverer = build_deliverer(config, core)
    retry_job = RetryJob(retry_store, retry_deliverer, poll_seconds=config.retry_poll_seconds)

    store, deliverer = build_deliverer(config, core)
    dispatcher = Dispatcher(store, deliverer)

    consumer = Consumer(
        config.amqp_url,
        QUEUE,
        list(events.BINDINGS),
        dispatcher.handle,
    )

    def shutdown(signum, frame):
        log.info("signal %s received, shutting down", signum)
        retry_job.stop(timeout=0)
        consumer.stop()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    retry_job.start()
    log.info("consuming %s", QUEUE)
    try:
        consumer.run_forever()
    finally:
        retry_job.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
