import json
import smtplib
from email.message import EmailMessage
from typing import Any, ClassVar

import httpx
import pytest
from fastapi import FastAPI, Request
from pydantic import SecretStr

from app.auth.router import _require_delivery
from app.core.config import Settings
from app.core.errors import ApiError
from app.core.mail import Email, LogMailer, SmtpMailer, create_mailer, one_line


class FakeSmtp:
    sessions: ClassVar[list["FakeSmtp"]] = []

    def __init__(self, host: str, port: int, **kwargs: Any) -> None:
        self.address = (host, port)
        self.tls = "context" in kwargs  # SMTP_SSL gets a context; plain SMTP upgrades later
        self.login_as: tuple[str, str] | None = None
        self.sent: list[EmailMessage] = []
        FakeSmtp.sessions.append(self)

    def __enter__(self) -> "FakeSmtp":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def starttls(self, context: object) -> None:
        self.tls = True

    def login(self, username: str, password: str) -> None:
        self.login_as = (username, password)

    def send_message(self, message: EmailMessage) -> None:
        assert self.tls, "never send credentials or mail before TLS"
        self.sent.append(message)


@pytest.fixture(autouse=True)
def fake_smtp(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BREVO_API_KEY", "")
    monkeypatch.setenv("MAIL_RELAY_KEY", "")
    monkeypatch.setenv("MAIL_FROM", "")
    FakeSmtp.sessions = []
    monkeypatch.setattr(smtplib, "SMTP", FakeSmtp)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSmtp)


@pytest.mark.parametrize("status", [201, 401, 429])
async def test_brevo_delivery(monkeypatch: pytest.MonkeyPatch, status: int) -> None:
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(status, json={"message": "private provider details"})

    transport = httpx.MockTransport(handle)
    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client(transport=transport, **kw))
    mailer = create_mailer(
        Settings(
            brevo_api_key=SecretStr("sample-key"),
            mail_from="sender@example.com",
            smtp_host="smtp.example.com",
        )
    )
    email = Email("ada@example.com", "Verify", "https://example.com/verify-email#token=abc")
    if status == 201:
        await mailer.send(email)
    else:
        with pytest.raises(RuntimeError, match=str(status)) as error:
            await mailer.send(email)
        assert "private" not in str(error.value)
    [request] = requests
    assert str(request.url) == "https://api.brevo.com/v3/smtp/email"
    assert request.method == "POST"
    assert request.headers["api-key"] == "sample-key"
    assert json.loads(request.content) == {
        "sender": {"name": "CollabEdit", "email": "sender@example.com"},
        "to": [{"email": email.to}],
        "subject": email.subject,
        "textContent": email.text,
    }
    assert not FakeSmtp.sessions


async def test_relay_requires_accepted_response(monkeypatch: pytest.MonkeyPatch) -> None:
    key = "x" * 48
    statuses = iter([201, 200])

    def handle(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://editor.example.org/api/mail-delivery"
        assert request.headers["Authorization"] == f"Bearer {key}"
        assert json.loads(request.content)["text"] == "verification link"
        return httpx.Response(next(statuses))

    transport = httpx.MockTransport(handle)
    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client(transport=transport, **kw))
    mailer = create_mailer(
        Settings(mail_relay_key=SecretStr(key), frontend_url="https://editor.example.org")
    )
    message = Email("ada@example.org", "Confirm", "verification link")
    await mailer.send(message)
    with pytest.raises(RuntimeError, match="200"):
        await mailer.send(message)


def test_brevo_requires_sender() -> None:
    with pytest.raises(ValueError, match="MAIL_FROM"):
        create_mailer(Settings(brevo_api_key=SecretStr("sample-key"), mail_from=""))


def test_without_an_smtp_host_emails_are_only_logged() -> None:
    assert isinstance(create_mailer(Settings(smtp_host="")), LogMailer)


async def test_logged_emails_show_their_links_only_outside_production(
    capsys: pytest.CaptureFixture[str],
) -> None:
    production = Settings(env="production", smtp_host="", jwt_secret="x" * 40, cookie_secure=True)
    email = Email(to="ada@example.com", subject="Reset", text="https://app/reset#token=SECRET")

    await create_mailer(Settings(smtp_host="", env="development")).send(email)
    shown = capsys.readouterr().out
    await create_mailer(production).send(email)
    hidden = capsys.readouterr().out

    assert "token=SECRET" in shown
    assert "no provider configured" in hidden
    assert "ada@example.com" not in hidden
    assert "token=SECRET" not in hidden


def test_unconfigured_production_delivery_returns_unavailable() -> None:
    settings = Settings(env="production", smtp_host="", jwt_secret="x" * 40, cookie_secure=True)
    app = FastAPI()
    request = Request({"type": "http", "app": app})
    app.state.mailer = create_mailer(settings)
    with pytest.raises(ApiError) as error:
        _require_delivery(request, settings)
    assert error.value.status_code == 503
    assert error.value.code == "email_unavailable"
    app.state.mailer = create_mailer(Settings(brevo_api_key=SecretStr("key"), mail_from="a@b.co"))
    _require_delivery(request, settings)


@pytest.mark.parametrize("port", [465, 587])
async def test_smtp_sends_over_tls_with_the_configured_account(port: int) -> None:
    mailer = create_mailer(
        Settings(
            smtp_host="smtp.example.com",
            smtp_port=port,
            smtp_username="bot@example.com",
            smtp_password=SecretStr("app-password"),
        )
    )
    assert isinstance(mailer, SmtpMailer)

    await mailer.send(Email(to="ada@example.com", subject="Hello", text="Body"))

    [session] = FakeSmtp.sessions
    assert session.address == ("smtp.example.com", port)
    assert session.login_as == ("bot@example.com", "app-password")
    [message] = session.sent
    assert (message["From"], message["To"], message["Subject"]) == (
        "bot@example.com",
        "ada@example.com",
        "Hello",
    )
    assert message.get_content().strip() == "Body"


def test_header_text_is_one_bounded_line() -> None:
    assert one_line("Line one\r\nBcc: someone@example.com") == "Line one Bcc: someone@example.com"
    assert one_line("x" * 200, 10) == "xxxxxxxxx…"
