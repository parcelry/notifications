import logging
import smtplib
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

log = logging.getLogger("mailer.smtp")


class MailError(Exception):
    pass


class SmtpMailer:
    """Plain SMTP, no auth and no TLS: the relay lives inside the cluster."""

    def __init__(self, host, port, mail_from, timeout=10):
        self.host = host
        self.port = port
        self.mail_from = mail_from
        self.timeout = timeout

    def send(self, to, subject, body, headers=None):
        msg = EmailMessage()
        msg["From"] = self.mail_from
        msg["To"] = to
        msg["Subject"] = subject
        msg["Date"] = formatdate(localtime=False)
        msg["Message-ID"] = make_msgid(domain="parcelry.example")
        for name, value in (headers or {}).items():
            msg[name] = value
        msg.set_content(body)

        try:
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                smtp.send_message(msg)
        except (smtplib.SMTPException, OSError) as exc:
            raise MailError("smtp %s:%s: %s" % (self.host, self.port, exc)) from exc
        log.info("mail sent to=%s subject=%r", to, subject)
