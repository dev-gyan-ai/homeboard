import re
from http.cookies import SimpleCookie

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.email import EmailMessage
from app.modules.auth.models import User

SIGN_UP_BODY = {"name": "Ann Builder", "email": "ann@example.com", "password": "correct-horse-1"}
TOKEN_RE = re.compile(r"#token=([A-Za-z0-9_-]+)")


def cookies_of(response: httpx.Response) -> dict[str, SimpleCookie]:
    """Parse every Set-Cookie header of a response into {name: morsel-holder}."""
    parsed: dict[str, SimpleCookie] = {}
    for header in response.headers.get_list("set-cookie"):
        jar: SimpleCookie = SimpleCookie()
        jar.load(header)
        for name in jar:
            parsed[name] = jar
    return parsed


def token_from(message: EmailMessage) -> str:
    match = TOKEN_RE.search(message.text)
    assert match, message.text
    return match.group(1)


async def count_users(db: AsyncSession, email: str | None = None) -> int:
    stmt = select(func.count()).select_from(User)
    if email:
        stmt = stmt.where(User.email == email)
    return int((await db.execute(stmt)).scalar_one())
