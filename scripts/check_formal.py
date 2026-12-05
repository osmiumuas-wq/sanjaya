"""Model-check the order state machine and prove each invariant is load-bearing.

The specification in ``formal/`` must check clean under TLC. Each mutant then removes
the guards that enforce one property, and TLC must report the matching invariant, so
every property is shown to depend on the code that enforces it rather than holding by
construction.

The TLA+ tools jar is not committed. Fetch it from the URL in
``formal/tools.lock.json`` and keep it at ``formal/tools/tla2tools.jar``; this script
verifies its SHA-256 and size before running it.

Usage: ``uv run --no-sync python scripts/check_formal.py``
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Final

REPOSITORY: Final = Path(__file__).resolve().parents[1]
FORMAL: Final = REPOSITORY / "formal"
SPEC: Final = FORMAL / "OrderStateMachine.tla"
MODEL: Final = FORMAL / "OrderStateMachineModel.tla"
CONFIG: Final = FORMAL / "OrderStateMachine.cfg"
LOCK: Final = FORMAL / "tools.lock.json"
DEFAULT_JAR: Final = FORMAL / "tools" / "tla2tools.jar"

# name, the guards removed (old text, replacement), and the invariant that must
# then fail. Each removed guard is a plausible bug: a window that starts and an order
# that is sent without a delivered notice, a cap or cash check skipped at send time,
# a kill switch that forgets the standing book.
MUTANTS: Final[tuple[tuple[str, tuple[tuple[str, str], ...], str], ...]] = (
    (
        "delivery-not-required",
        (
            (
                '    /\\ delivered[d]\n    /\\ status\' = [status EXCEPT ![d] = "cleared"]',
                '    /\\ status\' = [status EXCEPT ![d] = "cleared"]',
            ),
            (
                "    /\\ delivered[d]\n    /\\ session",
                "    /\\ session",
            ),
        ),
        "NoOrderWithoutNotice",
    ),
    (
        "execute-ignores-cap",
        (
            (
                "    /\\ cash >= value[d]\n    /\\ position[symbol[d]] + value[d] <= CapValue",
                "    /\\ cash >= value[d]",
            ),
        ),
        "NoPositionAboveCap",
    ),
    (
        "execute-ignores-cash",
        (
            (
                "    /\\ cash >= value[d]\n    /\\ position[symbol[d]] + value[d] <= CapValue",
                "    /\\ position[symbol[d]] + value[d] <= CapValue",
            ),
        ),
        "NoLeverage",
    ),
    (
        "kill-keeps-standing-book",
        (
            (
                "    /\\ standing' = [s \\in Symbols |-> FALSE]",
                "    /\\ standing' = standing",
            ),
        ),
        "NoExecutableAfterKill",
    ),
)


def _jar_path(argument: str | None) -> Path:
    if argument:
        return Path(argument)
    override = os.environ.get("TLA2TOOLS_JAR")
    if override:
        return Path(override)
    return DEFAULT_JAR


def _verify_jar(jar: Path) -> None:
    """Refuse a jar that does not match the pinned digest and size."""
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    expected = str(lock["sha256"]).lower()
    expected_bytes = int(lock["bytes"])
    digest = hashlib.sha256(jar.read_bytes()).hexdigest()
    if digest != expected or jar.stat().st_size != expected_bytes:
        raise SystemExit(
            f"{jar} does not match formal/tools.lock.json. Download the pinned "
            f"release from {lock['url']} and replace it."
        )


def _java() -> str:
    executable = shutil.which("java")
    if executable is None:
        raise SystemExit("java is not on PATH; install Java 11 or later")
    return executable


def _tlc(java: str, jar: Path, workdir: Path, metadir: Path) -> tuple[int, str]:
    command = [
        java,
        "-XX:+UseParallelGC",
        "-cp",
        str(jar.resolve()),
        "tlc2.TLC",
        "-config",
        CONFIG.name,
        "-metadir",
        str(metadir),
        MODEL.name,
    ]
    try:
        completed = subprocess.run(  # noqa: S603 - fixed arguments, no shell
            command,
            cwd=workdir,
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return 1, "TLC did not finish within 600 seconds"
    return completed.returncode, completed.stdout + completed.stderr


def _prepare(workdir: Path, spec_text: str) -> None:
    for source in (MODEL, CONFIG):
        shutil.copy2(source, workdir / source.name)
    (workdir / SPEC.name).write_text(spec_text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Model-check the order state machine")
    parser.add_argument("--jar", help="path to tla2tools.jar (default: formal/tools)")
    arguments = parser.parse_args()
    jar = _jar_path(arguments.jar)
    if not jar.is_file():
        raise SystemExit(f"{jar} is missing; see formal/README.md for the fetch command")
    _verify_jar(jar)
    java = _java()
    spec_text = SPEC.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="sanjaya-formal-") as raw:
        workdir = Path(raw)
        _prepare(workdir, spec_text)
        code, output = _tlc(java, jar, workdir, workdir / "states-baseline")
        if code != 0 or "No error has been found" not in output:
            print(output[-4000:])
            print("FAIL the specification does not check clean")
            return 1
        print("PASS the specification checks clean")
        for name, edits, invariant in MUTANTS:
            mutated = spec_text
            for old, new in edits:
                count = mutated.count(old)
                if count != 1:
                    print(f"FAIL {name}: guard matched {count} times, expected once")
                    return 1
                mutated = mutated.replace(old, new)
            _prepare(workdir, mutated)
            code, output = _tlc(java, jar, workdir, workdir / f"states-{name}")
            expected = f"Invariant {invariant} is violated"
            if code == 0 or expected not in output:
                print(output[-4000:])
                print(f"FAIL {name}: expected {invariant} to fail")
                return 1
            print(f"PASS {name} is rejected by {invariant}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
