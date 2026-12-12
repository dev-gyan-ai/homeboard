from app.core.email import EmailMessage


class MemoryEmailSender:
    """Test double for EmailSender: collects messages in `.outbox`."""

    def __init__(self) -> None:
        self.outbox: list[EmailMessage] = []

    async def send(self, msg: EmailMessage) -> None:
        self.outbox.append(msg)

    def to(self, address: str) -> list[EmailMessage]:
        return [m for m in self.outbox if m.to == address]
