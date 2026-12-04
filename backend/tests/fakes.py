class FakeEmailSender:
    """Remembers the emails instead of sending them. Never prints anything."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []  # (to, link)

    def send_login_link(self, to: str, link: str) -> None:
        self.sent.append((to, link))

    @property
    def last_token(self) -> str:
        """The token inside the most recent login link."""
        return self.sent[-1][1].split("token=")[1]
