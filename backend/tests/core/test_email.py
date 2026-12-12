import json

import httpx
import pytest

from app.core.config import Settings
from app.core.email import (
    EmailMessage,
    ResendEmailSender,
    SmtpEmailSender,
    get_email_sender,
    render_email,
)
from app.core.errors import ServiceUnavailableError


def test_render_email_html_is_autoescaped_and_text_is_not() -> None:
    nasty = 'http://x/"><script>alert(1)</script>'
    subject, text, html = render_email("sign_up_notice", sign_in_url=nasty, reset_url=nasty)
    assert subject == "Someone tried to sign up with your email"
    assert "<script>" in text
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_user_supplied_name_is_not_rendered_in_emails() -> None:
    for template in ("verify_email", "password_reset"):
        _, text, html = render_email(template, name="Call 555-0100 now", link="http://x/#token=t")
        assert "555" not in text
        assert "555" not in html
        assert "http://x/#token=t" in text
        assert "http://x/#token=t" in html


def test_sender_selection(settings: Settings) -> None:
    resend = settings.model_copy(update={"resend_api_key": "re_123"})
    assert isinstance(get_email_sender(resend), ResendEmailSender)
    smtp = settings.model_copy(update={"resend_api_key": None, "smtp_host": "mailpit"})
    assert isinstance(get_email_sender(smtp), SmtpEmailSender)
    none = settings.model_copy(update={"resend_api_key": None, "smtp_host": None})
    with pytest.raises(ServiceUnavailableError):
        get_email_sender(none)


async def test_resend_sender_posts_expected_payload() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"id": "1"})

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    sender = ResendEmailSender("re_key", "Builders <a@b.test>", http=http)
    await sender.send(EmailMessage(to="x@example.com", subject="S", text="T", html="<p>H</p>"))
    request = seen[0]
    assert str(request.url) == "https://api.resend.com/emails"
    assert request.headers["authorization"] == "Bearer re_key"
    body = json.loads(request.content)
    assert body["to"] == ["x@example.com"]
    assert body["subject"] == "S"
    await http.aclose()


async def test_resend_failure_is_service_unavailable() -> None:
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    sender = ResendEmailSender("k", "a@b.test", http=http)
    with pytest.raises(ServiceUnavailableError):
        await sender.send(EmailMessage(to="x@example.com", subject="S", text="T", html="H"))
    await http.aclose()
