"""Worker process: consumes events and sends mail.

    python -m mailer.worker
"""
import logging
import signal
import sys

from parcelry_common import logging as common_logging
from parcelry_common.events import Consumer

from mailer import events
from mailer.config import Config
from mailer.core import build_client
from mailer.db import Database
from mailer.handlers import Handler
from mailer.mailer import SmtpMailer

log = logging.getLogger("mailer.worker")

QUEUE = "mailer.events"


def main():
    config = Config()
    common_logging.setup(config.log_level)

    handler = Handler(
        Database(config),
        build_client(config),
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
