"""Inspect actual emitted output using invented credentials, never local secrets."""

import io
import json
import logging
from contextlib import redirect_stderr
from urllib.parse import quote, quote_plus

import pytest

from sanjaya.core.logging import SecretSafeFormatter, configure_logging
from sanjaya.core.settings import load_settings


def logger_for(settings):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(SecretSafeFormatter(settings.secrets()))
    logger = logging.Logger("synthetic")
    logger.addHandler(handler)
    return logger, stream


def test_registered_values_arguments_nested_fields_and_encodings() -> None:
    secret = 'synthetic-p@ss /"\nword'  # noqa: S105 - invented test credential
    settings = load_settings(environ={"POSTGRES_PASSWORD": secret})
    logger, stream = logger_for(settings)
    logger.info(
        "raw=%s encoded=%s plus=%s",
        secret,
        quote(secret, safe=""),
        quote_plus(secret),
        extra={"payload": {"password": "unregistered-value", "nested": [secret]}},
    )
    output = stream.getvalue()
    for value in (
        secret,
        quote(secret, safe=""),
        quote_plus(secret),
        "unregistered-value",
        json.dumps(secret)[1:-1],
    ):
        assert value not in output
    payload = json.loads(output)
    assert payload["fields"]["payload"]["password"] == "[REDACTED]"  # noqa: S105
    assert payload["fields"]["payload"]["nested"] == ["[REDACTED]"]


def test_exception_chain_cached_exception_and_stack_are_redacted() -> None:
    secret = "synthetic-exception-token"  # noqa: S105 - invented test credential
    settings = load_settings(environ={"ANTHROPIC_API_KEY": secret})
    logger, stream = logger_for(settings)
    try:
        try:
            raise ValueError(secret)
        except ValueError as error:
            raise RuntimeError("wrapper " + secret) from error
    except RuntimeError:
        logger.exception("failed %s", secret)
    record = logging.LogRecord("test", logging.ERROR, __file__, 1, "cached", (), None)
    record.exc_text = secret
    record.stack_info = secret
    logger.handle(record)
    assert secret not in stream.getvalue()
    assert "RuntimeError" in stream.getvalue()
    assert record.exc_text == secret  # Shared records remain untouched.


def test_sensitive_keys_and_url_credentials_without_registration() -> None:
    logger, stream = logger_for(load_settings(environ={}))
    logger.info(
        "connect redis://alice:synthetic-url@localhost:6379/0",
        extra={
            "payload": {
                "Authorization": "Bearer synthetic-auth",
                "api-key": "synthetic-key",
                "nested": {"clientSecret": "hidden"},
            }
        },
    )
    output = stream.getvalue()
    for value in ("synthetic-url", "synthetic-auth", "synthetic-key", "hidden"):
        assert value not in output
    assert "localhost:6379/0" in output


def test_redis_password_is_registered_separately() -> None:
    settings = load_settings(environ={"REDIS_URL": "redis://user:synthetic%2Fcache@localhost/0"})
    logger, stream = logger_for(settings)
    logger.info("password=%s", "synthetic/cache")
    assert "synthetic" not in json.loads(stream.getvalue())["message"]


def test_formatter_failure_does_not_fall_back_to_raw_record() -> None:
    class BrokenMessage:
        def __str__(self):
            raise ValueError("synthetic-private")

    logger, stream = logger_for(load_settings(environ={}))
    logger.info(BrokenMessage())
    output = stream.getvalue()
    assert "synthetic-private" not in output
    assert json.loads(output)["message"] == "Log event suppressed: formatting failed"


def test_recursive_payload_does_not_leak_or_crash() -> None:
    payload: dict[str, object] = {"password": "synthetic-cycle"}
    payload["self"] = payload
    logger, stream = logger_for(load_settings(environ={}))
    logger.info("cycle", extra={"payload": payload})
    assert "synthetic-cycle" not in stream.getvalue()
    assert json.loads(stream.getvalue())


def test_configuring_twice_emits_once_with_latest_credentials() -> None:
    root = logging.getLogger()
    old_handlers, old_level = root.handlers[:], root.level
    stream = io.StringIO()
    settings = load_settings(environ={"POSTGRES_PASSWORD": "synthetic-latest"})
    try:
        configure_logging(settings, stream=stream)
        configure_logging(settings, stream=stream)
        logging.getLogger("sanjaya.child").warning("token=%s", "synthetic-latest")
        assert len(stream.getvalue().splitlines()) == 1
        assert "synthetic-latest" not in stream.getvalue()
    finally:
        root.handlers = old_handlers
        root.setLevel(old_level)


def test_mapping_messages_and_arguments_mask_unknown_sensitive_fields() -> None:
    logger, stream = logger_for(load_settings(environ={}))
    logger.info({"password": "synthetic-unregistered-message"})
    logger.info("credentials=%s", {"token": "synthetic-unregistered-argument"})
    assert "synthetic-unregistered" not in stream.getvalue()


def test_output_failure_never_dumps_unsanitised_record() -> None:
    class BrokenStream(io.StringIO):
        def write(self, text: str) -> int:
            raise OSError("sink unavailable")

    root = logging.getLogger()
    old_handlers, old_level = root.handlers[:], root.level
    stderr = io.StringIO()
    settings = load_settings(environ={"POSTGRES_PASSWORD": "synthetic-sink-failure"})
    try:
        configure_logging(settings, stream=BrokenStream())
        with redirect_stderr(stderr):
            root.error("credential=%s", "synthetic-sink-failure")
        assert "synthetic-sink-failure" not in stderr.getvalue()
    finally:
        root.handlers = old_handlers
        root.setLevel(old_level)


@pytest.mark.parametrize(
    "registered,value", [("123456789123", 123456789123), ("12345.67", 12345.67)]
)
def test_numeric_fields_cannot_expose_registered_identifiers(registered, value) -> None:
    settings = load_settings(environ={"TELEGRAM_CHAT_ID": registered})
    logger, stream = logger_for(settings)
    logger.info("numeric context", extra={"nested": {"recipient": value}, "attempt": 2})
    output = stream.getvalue()
    assert registered not in output
    assert json.loads(output)["fields"]["attempt"] == 2
