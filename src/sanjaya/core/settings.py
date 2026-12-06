"""Explicit, immutable configuration; no credential discovery or login automation."""

import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Annotated

from dotenv.parser import parse_stream
from pydantic import BaseModel, ConfigDict, Field, SecretStr

Port = Annotated[int, Field(ge=1, le=65535)]
_FORBIDDEN = re.compile(r"TOTP|AUTHENTICATOR|(?:BROKER|KITE)_(?:PASSWORD|PIN)", re.I)


class SettingsError(ValueError):
    """Value-free configuration failure safe for ordinary error reporting."""


class Settings(BaseModel):
    """Credentials require explicit get_secret_value() at their consumer boundary."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    postgres_user: str = "sanjaya"
    postgres_password: SecretStr = SecretStr("")
    postgres_db: str = "sanjaya"
    postgres_host: str = "localhost"
    postgres_port: Port = 5432
    redis_url: SecretStr = SecretStr("redis://localhost:6379/0")
    dagster_port: Port = 3000
    raw_store_root: Path = Path("data/raw")
    valkey_host: str = "localhost"
    anthropic_api_key: SecretStr = SecretStr("")
    kite_api_key: SecretStr = SecretStr("")
    kite_api_secret: SecretStr = SecretStr("")
    upstox_analytics_token: SecretStr = SecretStr("")
    telegram_bot_token: SecretStr = SecretStr("")
    telegram_chat_id: SecretStr = SecretStr("")

    def secrets(self) -> tuple[SecretStr, ...]:
        """Supply masked values to the log boundary, without exposing them in repr."""
        return tuple(value for value in self.__dict__.values() if isinstance(value, SecretStr))


def load_settings(
    *, env_file: Path | None = None, environ: Mapping[str, str] | None = None
) -> Settings:
    """Load an explicitly named file, then recognised environment overrides.

    No implicit .env search, interpolation, os.environ mutation or file writes.
    Parse/validation exceptions are discarded before raising a safe error so
    callers cannot accidentally print their original input-bearing context.
    """
    try:
        allowed = {key.upper(): key for key in Settings.model_fields}
        values: dict[str, str] = {}
        if env_file is not None:
            with env_file.open(encoding="utf-8") as stream:
                for binding in parse_stream(stream):
                    if binding.error:
                        raise ValueError
                    key = binding.key
                    if key is None:
                        continue
                    if key not in allowed or key in values or binding.value is None:
                        raise ValueError
                    values[key] = binding.value
        environment = os.environ if environ is None else environ
        if any(_FORBIDDEN.search(key) for key in environment):
            raise ValueError
        values.update({key: value for key, value in environment.items() if key in allowed})
        return Settings.model_validate({allowed[key]: value for key, value in values.items()})
    except (OSError, UnicodeError, ValueError, TypeError):
        pass
    raise SettingsError("Invalid configuration; check the declared settings and file locally")
