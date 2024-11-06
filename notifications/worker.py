"""Worker process: consumes events and sends mail.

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
from notifications.handlers import Handler
from notifications.mailer import SmtpMailer

log = logging.getLogger("mailer.worker")

QUEUE = "mailer.events"


def main():
    config = Config()
    common_logging.setup(config.log_level)

    handler = Handler(
        Database(config),
        CoreDirectory(build_client(config), ttl=config.core_cache_seconds),
        SmtpMailer(config.smtp_host, config.smtp_port, config.mail_from),
    )
    consumer = Consumer(
        config.amqp_url,
        QUEUE,
        list(events.BINDINGS),
        handler.handle,
    )

    def shutdown(signum, frame):
        log.info("signal %s received, shutting down", signum)
        consumer.stop()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    log.info("consuming %s", QUEUE)
    consumer.run_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
