"""Configuration failures must never disclose supplied values."""

import os
import traceback
from pathlib import Path

import pytest
from pydantic import ValidationError

from sanjaya.core.settings import SettingsError, load_settings


def test_explicit_file_precedence_and_literal_values(tmp_path: Path) -> None:
    path = tmp_path / "settings.env"
    path.write_text(
        'POSTGRES_PORT=5440\nPOSTGRES_PASSWORD="synthetic-${HOME}"\n'
        "ANTHROPIC_API_KEY='synthetic\nmultiline'\n",
        encoding="utf-8",
    )
    before = dict(os.environ)
    settings = load_settings(env_file=path, environ={"POSTGRES_PORT": "5441"})
    assert settings.postgres_port == 5441
    assert settings.postgres_password.get_secret_value() == "synthetic-${HOME}"
    assert settings.anthropic_api_key.get_secret_value() == "synthetic\nmultiline"
    assert dict(os.environ) == before
    assert "synthetic" not in repr(settings)
    assert "synthetic" not in settings.model_dump_json()


def test_no_implicit_file_discovery(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / ".env").write_text("POSTGRES_PASSWORD=synthetic-unwanted", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert load_settings(environ={}).postgres_password.get_secret_value() == ""


@pytest.mark.parametrize(
    "content",
    [
        'POSTGRES_PASSWORD="synthetic-unclosed',
        "POSTGRES_PASSWORD=synthetic-one\nPOSTGRES_PASSWORD=synthetic-two",
        "UNKNOWN_SYNTHETIC=synthetic-value",
        "POSTGRES_PASSWORD",
        "KITE_PASSWORD=synthetic-forbidden",
        "POSTGRES_PORT=synthetic-invalid",
        "POSTGRES_PORT=0",
        "DAGSTER_PORT=65536",
    ],
)
def test_invalid_files_fail_without_values_or_context(tmp_path: Path, content: str) -> None:
    path = tmp_path / "settings.env"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(SettingsError) as caught:
        load_settings(env_file=path, environ={})
    assert "synthetic" not in str(caught.value)
    assert caught.value.__context__ is None
    assert caught.value.__cause__ is None


@pytest.mark.parametrize("key", ["BROKER_PASSWORD", "KITE_PIN", "TOTP_SECRET", "AUTHENTICATOR"])
def test_forbidden_environment_credentials(key: str) -> None:
    with pytest.raises(SettingsError):
        load_settings(environ={key: "synthetic-forbidden"})


def test_missing_file_and_invalid_environment_are_safe(tmp_path: Path) -> None:
    for kwargs in (
        {"env_file": tmp_path / "synthetic-private-path"},
        {"environ": {"POSTGRES_PORT": "synthetic-invalid"}},
    ):
        with pytest.raises(SettingsError) as caught:
            load_settings(**kwargs)  # type: ignore[arg-type]
        assert "synthetic" not in str(caught.value)
        assert caught.value.__context__ is None
        assert "synthetic-invalid" not in "".join(traceback.format_exception(caught.value))


def test_environment_is_allowlisted_and_empty_override_is_respected(tmp_path: Path) -> None:
    path = tmp_path / "settings.env"
    path.write_text("POSTGRES_PASSWORD=synthetic-file", encoding="utf-8")
    settings = load_settings(env_file=path, environ={"POSTGRES_PASSWORD": "", "PATH": "ignored"})
    assert settings.postgres_password.get_secret_value() == ""
    with pytest.raises(ValidationError):
        settings.postgres_port = 99
