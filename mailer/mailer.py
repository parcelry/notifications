import logging

import requests

log = logging.getLogger("mailer.sendgrid")

SENDGRID_URL = "https://api.sendgrid.com/v3/mail/send"


class MailError(Exception):
    pass


class SendGridMailer:
    def __init__(self, api_key, mail_from, timeout=10):
        self.api_key = api_key
        self.mail_from = mail_from
        self.timeout = timeout

    def send(self, to, subject, body, headers=None):
        payload = {
            "personalizations": [{"to": [{"email": to}]}],
            "from": {"email": self.mail_from},
            "subject": subject,
            "content": [{"type": "text/plain", "value": body}],
        }
        try:
            resp = requests.post(
                SENDGRID_URL,
                json=payload,
                headers={"Authorization": "Bearer %s" % self.api_key},
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise MailError("sendgrid: %s" % exc) from exc
        if resp.status_code >= 300:
            raise MailError("sendgrid answered HTTP %d" % resp.status_code)
        log.info("mail sent to=%s subject=%r", to, subject)
