"""Redaction at application-owned log outputs, including formatted exceptions.

This is not a sandbox: direct prints and independent third-party handlers bypass
it. Configure at process startup before constructing credential-using clients.
"""

import json
import logging
import re
import sys
from collections.abc import Iterable
from copy import copy
from typing import TextIO
from urllib.parse import quote, quote_plus, unquote, urlsplit

from pydantic import SecretStr

from sanjaya.core.settings import Settings

_SENSITIVE_KEY = re.compile(
    r"password|passwd|secret|token|apikey|authorization|cookie|credential|chatid|totp",
    re.I,
)
_URL_CREDENTIALS = re.compile(r"(\b[a-z][a-z0-9+.-]*://)[^\s/@]*@", re.I)
_STANDARD_FIELDS = frozenset(logging.makeLogRecord({}).__dict__) | {"message", "asctime"}
_MASK = "[REDACTED]"


class SecretSafeFormatter(logging.Formatter):
    """Mask known values and credential-shaped fields without mutating records."""

    def __init__(self, secrets: Iterable[SecretStr]) -> None:
        super().__init__()
        variants: set[str] = set()
        for secret in secrets:
            value = secret.get_secret_value()
            if not value:
                continue
            values = {value}
            try:
                password = urlsplit(value).password
                if password:
                    values.add(unquote(password))
            except ValueError:
                pass
            for item in values:
                variants.update((item, quote(item, safe=""), quote_plus(item)))
                variants.add(json.dumps(item, ensure_ascii=True)[1:-1])
                variants.add(json.dumps(item, ensure_ascii=False)[1:-1])
        self._values = tuple(sorted(variants, key=len, reverse=True))

    def _redact(self, text: str) -> str:
        for value in self._values:
            text = text.replace(value, _MASK)
        return _URL_CREDENTIALS.sub(r"\1[REDACTED]@", text)

    def _clean(self, value: object, depth: int = 0) -> object:
        if depth > 12:
            return "[TRUNCATED]"
        if isinstance(value, SecretStr):
            return _MASK
        if isinstance(value, str):
            return self._redact(value)
        if isinstance(value, dict):
            return {
                self._redact(str(key)): (
                    _MASK
                    if _SENSITIVE_KEY.search(re.sub(r"[^a-z0-9]", "", str(key).lower()))
                    else self._clean(item, depth + 1)
                )
                for key, item in value.items()
            }
        if isinstance(value, (list, tuple)):
            return [self._clean(item, depth + 1) for item in value]
        if value is None or isinstance(value, (bool, int, float)):
            encoded = json.dumps(value, allow_nan=False)
            return _MASK if self._redact(encoded) != encoded else value
        # Arbitrary object reprs can expose internal credentials or throw.
        return "[OBJECT]"

    def format(self, record: logging.LogRecord) -> str:
        try:
            safe_record = copy(record)
            if isinstance(record.msg, (dict, list, tuple)):
                safe_record.msg = self._clean(record.msg)
            if isinstance(record.args, tuple):
                safe_record.args = tuple(self._clean(item) for item in record.args)
            elif isinstance(record.args, dict):
                cleaned = self._clean(record.args)
                if not isinstance(cleaned, dict):
                    raise TypeError
                safe_record.args = cleaned
            event: dict[str, object] = {
                "level": record.levelname,
                "logger": record.name,
                "message": safe_record.getMessage(),
                "fields": {
                    key: value
                    for key, value in record.__dict__.items()
                    if key not in _STANDARD_FIELDS
                },
            }
            if record.exc_info:
                event["exception"] = self.formatException(record.exc_info)
            elif record.exc_text:
                event["exception"] = record.exc_text
            if record.stack_info:
                event["stack"] = record.stack_info
            return json.dumps(self._clean(event), ensure_ascii=True, allow_nan=False)
        except Exception:
            # Never let StreamHandler.handleError print the original msg/args.
            return '{"message":"Log event suppressed: formatting failed"}'


class SecretSafeStreamHandler(logging.StreamHandler):
    """A failed sink must not trigger logging's raw message/argument dump."""

    def handleError(self, record: logging.LogRecord) -> None:
        # There is no safe fallback sink here. The caller must monitor its sink.
        # Do not delegate to logging.Handler.handleError, even in debug mode.
        pass


def configure_logging(settings: Settings, *, stream: TextIO | None = None) -> None:
    """Own the root output at application startup; repeated calls replace it.

    Independent child handlers remain their owner's responsibility. This API is
    for process entry points, never a library import or concurrent reconfiguration.
    """
    handler = SecretSafeStreamHandler(stream if stream is not None else sys.stderr)
    handler.setFormatter(SecretSafeFormatter(settings.secrets()))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
