"""The real CLI must reject invalid configuration before connecting."""

import os
import subprocess
import sys
from pathlib import Path


def test_cli_configuration_failure_does_not_echo_inputs() -> None:
    root = Path(__file__).resolve().parents[2]
    env = {**os.environ, "POSTGRES_PORT": "synthetic-invalid-port"}
    result = subprocess.run(  # noqa: S603 - fixed local script and synthetic arguments
        [sys.executable, str(root / "scripts/check_stack.py"), "verify", "synthetic-probe"],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 1
    assert "SettingsError" in result.stderr
    assert "synthetic-invalid-port" not in result.stderr + result.stdout
    assert "Traceback" not in result.stderr
