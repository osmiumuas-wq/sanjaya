"""Guards for hard rules in AGENTS.md that can already be checked."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

SECRET_WORDS = ("KEY", "SECRET", "TOKEN", "PASSWORD")
# The owner logs in to the broker personally every day (MASTER_PLAN.md 16.8), so no setting
# may ever hold the broker password, PIN or authenticator (TOTP) secret.
FORBIDDEN_SETTINGS = ("TOTP", "AUTHENTICATOR", "BROKER_PASSWORD", "BROKER_PIN", "KITE_PASSWORD")


def env_example() -> dict[str, str]:
    settings = {}
    for raw in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#"):
            key, _, value = line.partition("=")
            settings[key.strip()] = value.strip()
    return settings


def test_env_example_holds_no_secret_values() -> None:
    for key, value in env_example().items():
        if any(word in key for word in SECRET_WORDS):
            assert value == "", f"{key} must be empty in .env.example"


def test_no_setting_for_broker_login_secrets() -> None:
    for key in env_example():
        assert not any(word in key for word in FORBIDDEN_SETTINGS), key


def test_env_file_is_ignored_by_git() -> None:
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".env" in ignored
    assert "!.env.example" in ignored
