from __future__ import annotations

from pathlib import Path

import pytest

from subforge.config.loader import load_config
from subforge.domain.errors import ConfigError


def test_load_defaults() -> None:
    cfg = load_config()
    assert cfg.app.language == "id"
    assert cfg.translation.target_language == "id"
    assert cfg.subtitle.formats == ["srt", "ass", "vtt", "json"]
    assert cfg.jobs.max_parallel_jobs == 1
    assert cfg.vad.enabled is True
    assert cfg.vad.speech_pad_ms == 300
    assert cfg.translation.enabled is False
    assert cfg.subtitle.include_source_when_untranslated is True
    assert cfg.subtitle.bilingual_order == "source-first"


def test_load_from_toml_and_precedence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg_file = tmp_path / "cfg.toml"
    cfg_file.write_text(
        """
[app]
log_level = "WARNING"
data_dir = "~/sf-data"

[asr]
model = "base"
language = "ja"

[translation]
target_language = "id"
""".strip(),
        encoding="utf-8",
    )

    monkeypatch.setenv("SUBFORGE_LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("SUBFORGE_ASR_MODEL", "small")

    cfg = load_config(
        config_path=cfg_file,
        cli_overrides={"asr": {"model": "medium"}},
        environ={"SUBFORGE_LOG_LEVEL": "DEBUG", "SUBFORGE_ASR_MODEL": "small"},
    )
    # CLI override wins over env, env wins over file
    assert cfg.asr.model == "medium"
    assert cfg.app.log_level == "DEBUG"
    assert cfg.asr.language == "ja"
    assert str(cfg.resolved_data_dir()).endswith("sf-data")


def test_invalid_toml_raises(tmp_path: Path) -> None:
    bad = tmp_path / "bad.toml"
    bad.write_text("[app\nlog_level='INFO'", encoding="utf-8")
    with pytest.raises(ConfigError) as exc:
        load_config(config_path=bad)
    assert exc.value.exit_code == 2


def test_invalid_value_raises(tmp_path: Path) -> None:
    bad = tmp_path / "bad.toml"
    bad.write_text("[jobs]\nmax_parallel_jobs = 0\n", encoding="utf-8")
    with pytest.raises(ConfigError) as exc:
        load_config(config_path=bad)
    assert "max_parallel_jobs" in str(exc.value)


def test_unknown_key_rejected(tmp_path: Path) -> None:
    bad = tmp_path / "bad.toml"
    bad.write_text("[app]\nunknown_key = true\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(config_path=bad)
