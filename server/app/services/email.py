"""Sending the one-time sign-in code."""

import logging
import smtplib
from email.message import EmailMessage
from typing import Protocol

from app.core.config import Settings

log = logging.getLogger("jol.email")

SUBJECT = {"en": "Your JoL sign-in code", "ru": "Ваш код для входа в JoL"}
BODY = {
    "en": "Your JoL code is {code}. It works for {minutes} minutes. If you did not ask for it, "
          "ignore this message.",
    "ru": "Ваш код для входа в JoL: {code}. Он действует {minutes} мин. Если вы его не "
          "запрашивали, просто проигнорируйте письмо.",
}


class EmailSender(Protocol):
    def send_code(self, to: str, code: str, lang: str) -> None: ...


class ConsoleEmailSender:
    """Local development and staging without SMTP: the code goes to the log."""

    def __init__(self, minutes: int) -> None:
        self.minutes = minutes

    def send_code(self, to: str, code: str, lang: str) -> None:
        log.warning("E-mail code for %s: %s (console sender, nothing was sent)", to, code)


class SmtpEmailSender:
    def __init__(self, settings: Settings) -> None:
        self.s = settings

    def send_code(self, to: str, code: str, lang: str) -> None:
        lang = lang if lang in SUBJECT else "en"
        msg = EmailMessage()
        msg["Subject"] = SUBJECT[lang]
        msg["From"] = self.s.smtp_from
        msg["To"] = to
        msg.set_content(BODY[lang].format(code=code, minutes=self.s.email_code_minutes))
        with smtplib.SMTP(self.s.smtp_host, self.s.smtp_port, timeout=10) as smtp:
            smtp.starttls()
            if self.s.smtp_user:
                smtp.login(self.s.smtp_user, self.s.smtp_password)
            smtp.send_message(msg)


def make_sender(settings: Settings) -> EmailSender:
    if settings.email_sender == "smtp" and settings.smtp_host:
        return SmtpEmailSender(settings)
    return ConsoleEmailSender(settings.email_code_minutes)
