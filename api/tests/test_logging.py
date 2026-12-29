import json
import logging

import httpx
import pytest
from pydantic import ValidationError

from bool_api.alerts import TelegramAlerter
from bool_api.config import Settings
from bool_api.logging_setup import REDACTED, JsonFormatter, configure_logging, scrub


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("contact dana.cohen@example.co.il now", "contact [EMAIL] now"),
        ("call +972501234567", "call [PHONE]"),
        ("call +972 50-123-4567", "call [PHONE]"),
        ("call 050-1234567", "call [PHONE]"),
        ("token eyJhbGciOi.eyJzdWIiOi.c2lnbmF0dXJl here", "token [JWT] here"),
        (
            "POST https://api.telegram.org/bot123:AB-c_9/getMe",
            "POST https://api.telegram.org/bot[TOKEN]/getMe",
        ),
        ("job 42 matched candidate 7", "job 42 matched candidate 7"),
    ],
)
def test_scrub_free_text(raw: str, expected: str) -> None:
    assert scrub(raw) == expected


def test_scrub_sensitive_keys_recursively() -> None:
    data = {
        "user_id": "abc",
        "Email": "x@y.com",
        "nested": {"phone": "+972501234567", "note": "mail x@y.com"},
        "items": [{"token": "t"}],
    }
    assert scrub(data) == {
        "user_id": "abc",
        "Email": REDACTED,
        "nested": {"phone": REDACTED, "note": "mail [EMAIL]"},
        "items": [{"token": REDACTED}],
    }


def test_formatter_emits_cloud_logging_json() -> None:
    record = logging.LogRecord(
        "bool_api.test", logging.WARNING, __file__, 1, "user %s signed in", ("a@b.com",), None
    )
    record.match_id = "m-1"
    record.email = "a@b.com"
    entry = json.loads(JsonFormatter().format(record))
    assert entry["severity"] == "WARNING"
    assert entry["message"] == "user [EMAIL] signed in"
    assert entry["extra"] == {"match_id": "m-1", "email": REDACTED}


def test_internal_secret_must_be_long() -> None:
    with pytest.raises(ValidationError):
        Settings(internal_secret="too-short")


def test_api_requires_internal_secret() -> None:
    from bool_api.main import create_app

    with pytest.raises(RuntimeError, match="BOOL_INTERNAL_SECRET"):
        create_app(Settings(internal_secret=None))


@pytest.fixture
def restore_logging():
    names = ["", "httpx", "httpcore", "uvicorn", "uvicorn.error", "uvicorn.access"]
    loggers = [logging.getLogger(n) for n in names]
    saved = [(lg, lg.level, lg.handlers, lg.propagate) for lg in loggers]
    yield
    for lg, level, handlers, propagate in saved:
        lg.setLevel(level)
        lg.handlers = handlers
        lg.propagate = propagate


@pytest.mark.parametrize("level", ["INFO", "DEBUG"])
async def test_sending_an_alert_never_logs_the_bot_token(restore_logging, capsys, level) -> None:
    configure_logging(level)
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json={"ok": True}))
    async with httpx.AsyncClient(transport=transport) as http:
        await TelegramAlerter("123:SECRET", "1", "staging", http).send("evt")
        # Even a line that does include the URL is scrubbed.
        logging.getLogger("x").warning("failed: %s", "https://api.telegram.org/bot123:SECRET/x")
    out = capsys.readouterr().out
    assert "failed: " in out
    assert "SECRET" not in out
    assert "HTTP Request" not in out
