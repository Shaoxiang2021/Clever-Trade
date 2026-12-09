"""Minimal local .env loader for development; not used for cloud deployment.

The file is git-ignored and holds local secrets (API keys, SEC contact). Values are
never printed or logged; only variable names are returned to the caller.
"""

from __future__ import annotations

import os
import re
from collections.abc import MutableMapping
from pathlib import Path


DEFAULT_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
_LINE = re.compile(r"^(?:export\s+)?([A-Z_][A-Z0-9_]*)\s*=\s*(.*)$")


def _value(raw: str) -> str:
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        return raw[1:-1]
    return re.split(r"\s+#", raw, maxsplit=1)[0].strip()


def load_env_file(
    path: Path = DEFAULT_ENV_PATH, environ: MutableMapping[str, str] = os.environ
) -> tuple[str, ...]:
    """Fill unset variables from a KEY=VALUE file. Existing environment values win.

    A missing file is fine. Empty values are ignored so a copied template sets nothing.
    Returns the names that were set.
    """
    if not path.is_file():
        return ()
    loaded = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _LINE.match(stripped)
        if not match:
            raise ValueError(f"{path.name} line {number}: expected KEY=VALUE")
        name, value = match.group(1), _value(match.group(2))
        if value and name not in environ:
            environ[name] = value
            loaded.append(name)
    return tuple(loaded)
