"""Configuration shared by the Orbit server and CLI.

Precedence: environment (`ORBIT_*`) > orbit.json in the working directory >
built-in defaults. Both entry points call `load_config()` so a deployment
can flip one env var and affect every surface at once.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

DEFAULTS = {
    "host": "127.0.0.1",
    "port": 4820,
    "data_file": "orbit_data.json",
    "auth_secret": "dev-secret-change-me",
    "auth_disabled": True,      # samples run open; production flips this
}


@dataclass(frozen=True)
class Config:
    """Immutable snapshot of settings for one process."""

    host: str
    port: int
    data_file: str
    auth_secret: str
    auth_disabled: bool


def _read_config_file(path: Path) -> dict:
    """orbit.json values, or {} if the file is absent/invalid."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _env_overrides() -> dict:
    """Pick up ORBIT_HOST, ORBIT_PORT, … from the environment."""
    out: dict = {}
    for key in DEFAULTS:
        raw = os.environ.get(f"ORBIT_{key.upper()}")
        if raw is None:
            continue
        if isinstance(DEFAULTS[key], bool):
            out[key] = raw.lower() in ("1", "true", "yes", "on")
        elif isinstance(DEFAULTS[key], int):
            out[key] = int(raw)
        else:
            out[key] = raw
    return out


def load_config(config_path: str | None = None) -> Config:
    """Merge defaults ← file ← env into a frozen Config."""
    merged = dict(DEFAULTS)
    merged.update(_read_config_file(Path(config_path or "orbit.json")))
    merged.update(_env_overrides())
    known = {k: merged[k] for k in DEFAULTS}
    return Config(**known)
