"""Outbound email: SMTP (Mailpit locally) or Resend, plus Jinja2 rendering of templates."""

import asyncio
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage as MimeMessage
from pathlib import Path
from typing import Annotated, Any, Protocol

import httpx
from fastapi import Depends
from jinja2 import Environment, FileSystemLoader

from app.core.config import Settings, get_settings
from app.core.errors import ServiceUnavailableError

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates" / "email"
RESEND_URL = "https://api.resend.com/emails"


@dataclass(frozen=True, slots=True)
class EmailMessage:
    to: str
    subject: str
    text: str
    html: str


class EmailSender(Protocol):
    async def send(self, msg: EmailMessage) -> None: ...


class SmtpEmailSender:
    def __init__(self, host: str, port: int, sender: str) -> None:
        self._host, self._port, self._from = host, port, sender

    def _send_sync(self, msg: EmailMessage) -> None:
        mime = MimeMessage()
        mime["From"] = self._from
        mime["To"] = msg.to
        mime["Subject"] = msg.subject
        mime.set_content(msg.text)
        mime.add_alternative(msg.html, subtype="html")
        with smtplib.SMTP(self._host, self._port, timeout=10) as smtp:
            smtp.send_message(mime)

    async def send(self, msg: EmailMessage) -> None:
        await asyncio.to_thread(self._send_sync, msg)


class ResendEmailSender:
    def __init__(self, api_key: str, sender: str, http: httpx.AsyncClient | None = None) -> None:
        self._key, self._from, self._http = api_key, sender, http

    async def send(self, msg: EmailMessage) -> None:
        payload = {
            "from": self._from,
            "to": [msg.to],
            "subject": msg.subject,
            "text": msg.text,
            "html": msg.html,
        }
        headers = {"Authorization": f"Bearer {self._key}"}
        try:
            if self._http is not None:
                response = await self._http.post(RESEND_URL, json=payload, headers=headers)
            else:
                async with httpx.AsyncClient(timeout=10) as client:
                    response = await client.post(RESEND_URL, json=payload, headers=headers)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError("Email could not be sent.") from exc


def get_email_sender(settings: Annotated[Settings, Depends(get_settings)]) -> EmailSender:
    if settings.resend_api_key:
        return ResendEmailSender(settings.resend_api_key, settings.email_from)
    if not settings.smtp_host:
        raise ServiceUnavailableError("Email is not configured.")
    return SmtpEmailSender(settings.smtp_host, settings.smtp_port, settings.email_from)


_env = Environment(
    loader=FileSystemLoader(TEMPLATE_DIR),
    # on for the HTML templates; subject and text are plain
    autoescape=lambda name: bool(name and name.endswith(".html.j2")),  # noqa: S701
    keep_trailing_newline=True,
)


def render_email(template: str, /, **context: Any) -> tuple[str, str, str]:
    """Render `templates/email/<template>.{subject,txt,html}.j2` -> (subject, text, html)."""
    subject = _env.get_template(f"{template}.subject.j2").render(**context).strip()
    text = _env.get_template(f"{template}.txt.j2").render(**context)
    html = _env.get_template(f"{template}.html.j2").render(**context)
    return subject, text, html
