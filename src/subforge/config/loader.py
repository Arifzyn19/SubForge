from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from subforge.config.schema import SubforgeConfig
from subforge.domain.errors import ConfigError

ENV_PREFIX = "SUBFORGE_"
# Simple env aliases for common overrides.
ENV_ALIASES: dict[str, tuple[str, ...]] = {
    "SUBFORGE_LOG_LEVEL": ("app", "log_level"),
    "SUBFORGE_DATA_DIR": ("app", "data_dir"),
    "SUBFORGE_LANGUAGE": ("app", "language"),
    "SUBFORGE_FFMPEG_BINARY": ("media", "ffmpeg_binary"),
    "SUBFORGE_FFPROBE_BINARY": ("media", "ffprobe_binary"),
    "SUBFORGE_ASR_MODEL": ("asr", "model"),
    "SUBFORGE_ASR_LANGUAGE": ("asr", "language"),
    "SUBFORGE_TRANSLATION_MODEL_PATH": ("translation", "model_path"),
    "SUBFORGE_TARGET_LANGUAGE": ("translation", "target_language"),
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)  # type: ignore[arg-type]
        else:
            out[key] = value
    return out


def _set_nested(data: dict[str, Any], path: tuple[str, ...], value: Any) -> None:
    cur = data
    for key in path[:-1]:
        node = cur.get(key)
        if not isinstance(node, dict):
            node = {}
            cur[key] = node
        cur = node
    cur[path[-1]] = value


def _parse_env_value(raw: str) -> Any:
    lower = raw.strip().lower()
    if lower in {"true", "1", "yes", "on"}:
        return True
    if lower in {"false", "0", "no", "off"}:
        return False
    if raw.strip().isdigit():
        try:
            return int(raw.strip())
        except ValueError:
            return raw
    # allow comma list for formats
    if "," in raw:
        parts = [p.strip() for p in raw.split(",") if p.strip()]
        if parts:
            return parts
    return raw


def load_toml_file(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise ConfigError(f"Config file not found: {path}")
    if not path.is_file():
        raise ConfigError(f"Config path is not a file: {path}")
    try:
        with path.open("rb") as f:
            data = tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"Invalid TOML in {path}: {e}") from e
    except OSError as e:
        raise ConfigError(f"Cannot read config file {path}: {e}") from e
    if not isinstance(data, dict):
        raise ConfigError(f"Config root must be a table: {path}")
    return data


def env_overrides(environ: dict[str, str] | None = None) -> dict[str, Any]:
    env = dict(os.environ if environ is None else environ)
    out: dict[str, Any] = {}

    # generic nested form: SUBFORGE__section__key=value
    for name, raw in env.items():
        if not name.startswith(ENV_PREFIX + "_") and name.startswith("SUBFORGE__"):
            # SUBFORGE__translation__target_language
            parts = tuple(p.lower() for p in name.split("__")[1:] if p)
            if len(parts) >= 2:
                _set_nested(out, parts, _parse_env_value(raw))

    # explicit aliases (highest clarity)
    for name, path in ENV_ALIASES.items():
        if name in env:
            _set_nested(out, path, _parse_env_value(env[name]))
    return out


def load_config(
    *,
    config_path: str | Path | None = None,
    cli_overrides: dict[str, Any] | None = None,
    environ: dict[str, str] | None = None,
) -> SubforgeConfig:
    merged: dict[str, Any] = {}
    if config_path:
        merged = _deep_merge(merged, load_toml_file(Path(config_path).expanduser()))
    merged = _deep_merge(merged, env_overrides(environ))
    if cli_overrides:
        merged = _deep_merge(merged, cli_overrides)
    try:
        return SubforgeConfig.model_validate(merged)
    except ValidationError as e:
        lines = []
        for err in e.errors():
            loc = ".".join(str(x) for x in err.get("loc", [])) or "<root>"
            lines.append(f"{loc}: {err.get('msg')}")
        detail = "; ".join(lines)
        raise ConfigError(f"Invalid configuration: {detail}") from e
