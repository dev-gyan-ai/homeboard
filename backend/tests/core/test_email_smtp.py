import asyncio
import os
import uuid

import httpx
import pytest

from app.core.config import Settings
from app.core.email import EmailMessage, SmtpEmailSender


async def test_smtp_sender_delivers_to_mailpit(settings: Settings) -> None:
    """Real SMTP against the compose Mailpit; found again through its search API."""
    api = os.environ.get("MAILPIT_API_URL")
    if not api or not settings.smtp_host:
        pytest.skip("Mailpit is not configured (run inside docker compose)")
    nonce = uuid.uuid4().hex
    recipient = f"smtp-{nonce}@example.com"
    sender = SmtpEmailSender(settings.smtp_host, settings.smtp_port, settings.email_from)
    await sender.send(
        EmailMessage(to=recipient, subject=f"Hello {nonce}", text="plain body", html="<p>html</p>")
    )
    async with httpx.AsyncClient(base_url=api, timeout=5) as client:
        for _ in range(20):
            found = (await client.get("/api/v1/search", params={"query": f"to:{recipient}"})).json()
            if found["messages_count"]:
                break
            await asyncio.sleep(0.25)
        assert found["messages_count"] == 1
        message = found["messages"][0]
        assert message["Subject"] == f"Hello {nonce}"
        assert message["To"][0]["Address"] == recipient
        await client.request("DELETE", "/api/v1/messages", json={"IDs": [message["ID"]]})
