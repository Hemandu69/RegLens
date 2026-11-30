"""Sending email, free options only.

- file (default): writes each message to data/outbox/ and sends nothing. Safe for
  development and for checking a digest before turning email on.
- smtp: any SMTP server with STARTTLS, e.g. Gmail with an app password (free, ~500/day).
- resend: Resend's HTTP API (free tier, 100/day; needs a verified sending domain).
"""

import re
import smtplib
import ssl
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Protocol

import httpx

from reglens_core.config import Settings, settings


@dataclass
class Message:
    to: str
    subject: str
    text: str
    html: str
    reply_to: str | None = None  # e.g. the visitor who used the contact form


class Mailer(Protocol):
    name: str

    def send(self, m: Message) -> None: ...


class MailError(Exception):
    pass


class FileMailer:
    name = "file"

    def __init__(self, outbox: Path) -> None:
        self.outbox = outbox
        self.sent: list[Message] = []

    def send(self, m: Message) -> None:
        self.outbox.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
        safe = re.sub(r"[^a-z0-9]+", "-", m.to.lower()).strip("-")[:60]
        (self.outbox / f"{stamp}-{safe}.html").write_text(m.html, encoding="utf-8")
        (self.outbox / f"{stamp}-{safe}.txt").write_text(
            f"To: {m.to}\nSubject: {m.subject}\n\n{m.text}", encoding="utf-8"
        )
        self.sent.append(m)


class SmtpMailer:
    name = "smtp"

    def __init__(self, cfg: Settings) -> None:
        if not cfg.smtp_user or not cfg.smtp_password:
            raise MailError("EMAIL_BACKEND=smtp needs SMTP_USER and SMTP_PASSWORD")
        self.cfg = cfg

    def send(self, m: Message) -> None:
        msg = EmailMessage()
        msg["From"] = self.cfg.email_from
        msg["To"] = m.to
        msg["Subject"] = m.subject
        if m.reply_to:
            msg["Reply-To"] = m.reply_to
        msg.set_content(m.text)
        msg.add_alternative(m.html, subtype="html")
        try:
            with smtplib.SMTP(self.cfg.smtp_host, self.cfg.smtp_port, timeout=30) as smtp:
                smtp.starttls(context=ssl.create_default_context())
                smtp.login(self.cfg.smtp_user, self.cfg.smtp_password.get_secret_value())  # type: ignore[union-attr]
                smtp.send_message(msg)
        except (smtplib.SMTPException, OSError) as exc:
            raise MailError(f"SMTP send failed: {exc.__class__.__name__}") from exc


class ResendMailer:
    name = "resend"

    def __init__(self, cfg: Settings) -> None:
        if not cfg.resend_api_key:
            raise MailError("EMAIL_BACKEND=resend needs RESEND_API_KEY")
        self.cfg = cfg

    def send(self, m: Message) -> None:
        r = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {self.cfg.resend_api_key.get_secret_value()}"},  # type: ignore[union-attr]
            json={
                "from": self.cfg.email_from,
                "to": [m.to],
                "subject": m.subject,
                **({"reply_to": m.reply_to} if m.reply_to else {}),
                "text": m.text,
                "html": m.html,
            },
            timeout=30,
        )
        if r.status_code >= 300:
            raise MailError(f"Resend refused the email: HTTP {r.status_code}")


class MemoryMailer:
    """Keeps messages in a list instead of sending. Used by the test suite."""

    name = "memory"
    sent: list[Message] = []

    def send(self, m: Message) -> None:
        MemoryMailer.sent.append(m)


def make_mailer(cfg: Settings = settings) -> Mailer:
    backend = cfg.email_backend.lower().strip()
    if backend == "memory":
        return MemoryMailer()
    if backend == "file":
        return FileMailer(cfg.data_dir / "outbox")
    if backend == "smtp":
        return SmtpMailer(cfg)
    if backend == "resend":
        return ResendMailer(cfg)
    raise MailError(f"unknown EMAIL_BACKEND {cfg.email_backend!r}: use file, smtp or resend")
