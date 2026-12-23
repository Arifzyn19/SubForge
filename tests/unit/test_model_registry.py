from __future__ import annotations

import json
from pathlib import Path

import pytest

from subforge.config.loader import load_config
from subforge.models.registry import (
    ModelCapability,
    _load_model,
    check_language_support,
    configured_models,
    normalize_language_tag,
)


def _manifest(path: Path, *, task: str, runtime: str, **extra: object) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "subforge-model.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "model_id": path.name,
                "task": task,
                "runtime": runtime,
                **extra,
            }
        ),
        encoding="utf-8",
    )


def test_normalize_language_tags_and_reject_malformed() -> None:
    assert normalize_language_tag(" zh_hans ") == "zh-Hans"
    assert normalize_language_tag("en-us") == "en-US"
    assert normalize_language_tag("es-419") == "es-419"
    with pytest.raises(ValueError, match="Invalid language tag"):
        normalize_language_tag("invalid--tag")


def test_explicit_manifest_records_model_capabilities(tmp_path: Path) -> None:
    model_dir = tmp_path / "asr-model"
    _manifest(
        model_dir,
        task="asr",
        runtime="faster-whisper",
        supported_source_languages=["ja", "zh_hans"],
        supports_language_detection=True,
    )
    model = _load_model(
        task="asr",
        model_id=model_dir.name,
        model_path=model_dir,
        runtime="faster-whisper",
    )
    assert model.metadata_status == "declared"
    assert model.supported_source_languages == ("ja", "zh-Hans")
    assert model.detection_status() == "supported"
    assert model.language_status("zh-Hans", direction="source") == "supported"
    assert model.language_status("ko", direction="source") == "unsupported"


def test_unknown_capabilities_are_never_inferred_from_runtime(tmp_path: Path) -> None:
    model_dir = tmp_path / "installed-model"
    model_dir.mkdir()
    model = _load_model(
        task="asr",
        model_id=model_dir.name,
        model_path=model_dir,
        runtime="faster-whisper",
    )
    assert model.available
    assert model.metadata_status == "unknown"
    assert model.language_status("en", direction="source") == "unknown"
    assert model.detection_status() == "unknown"


def test_invalid_manifest_is_reported_without_claiming_support(tmp_path: Path) -> None:
    model_dir = tmp_path / "asr-model"
    _manifest(
        model_dir,
        task="translation",
        runtime="faster-whisper",
        supported_source_languages=["en"],
    )
    model = _load_model(
        task="asr",
        model_id=model_dir.name,
        model_path=model_dir,
        runtime="faster-whisper",
    )
    assert model.metadata_status == "invalid"
    assert model.error is not None
    assert model.language_status("en", direction="source") == "unknown"


def test_duplicate_normalized_tags_rejected(tmp_path: Path) -> None:
    model_dir = tmp_path / "asr-model"
    _manifest(
        model_dir,
        task="asr",
        runtime="faster-whisper",
        supported_source_languages=["en-us", "en-US"],
    )
    model = _load_model(
        task="asr",
        model_id=model_dir.name,
        model_path=model_dir,
        runtime="faster-whisper",
    )
    assert model.metadata_status == "invalid"
    assert "duplicate" in (model.error or "")


def test_capability_check_supported_unsupported_and_unknown() -> None:
    asr = ModelCapability(
        task="asr",
        model_id="asr",
        path="/asr",
        runtime="local",
        available=True,
        runtime_installed=True,
        metadata_status="declared",
        supported_source_languages=("ja",),
        supports_language_detection=True,
    )
    translator = ModelCapability(
        task="translation",
        model_id="translator",
        path="/translator",
        runtime="local",
        available=True,
        runtime_installed=True,
        metadata_status="declared",
        supported_target_languages=("id", "en"),
    )
    models = [asr, translator]
    assert check_language_support(models, source="ja", target="id")["overall"] == "supported"
    assert check_language_support(models, source="ko", target="id")["overall"] == "unsupported"
    unavailable_asr = ModelCapability(
        **(asr.to_dict() | {"available": False}),
    )
    assert check_language_support(
        [unavailable_asr, translator], source="auto", target="id"
    )["overall"] == "unknown"


def test_configured_models_are_local_only_and_defaults_unknown(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.toml"
    asr_dir = tmp_path / "asr"
    translation_model = tmp_path / "translation.gguf"
    asr_dir.mkdir()
    translation_model.write_bytes(b"not-loaded")
    cfg_path.write_text(
        f'[asr]\nmodel = "{asr_dir}"\n'
        f'[translation]\nmodel_path = "{translation_model}"\n',
        encoding="utf-8",
    )
    models = configured_models(load_config(config_path=cfg_path))
    assert len(models) == 2
    assert all(model.available for model in models)
    assert all(model.metadata_status == "unknown" for model in models)


def test_cli_model_and_language_commands_are_read_only(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from subforge.cli.app import app

    cfg_path = tmp_path / "config.toml"
    asr_dir = tmp_path / "asr"
    translation_model = tmp_path / "translation.gguf"
    asr_dir.mkdir()
    translation_model.write_bytes(b"model")
    _manifest(
        asr_dir,
        task="asr",
        runtime="faster-whisper",
        supported_source_languages=["ja"],
        supports_language_detection=True,
    )
    _manifest(
        translation_model.parent / "wrong-location",
        task="translation",
        runtime="llama-cpp",
        supported_target_languages=["id"],
    )
    cfg_path.write_text(
        f'[asr]\nmodel = "{asr_dir}"\n'
        f'[translation]\nmodel_path = "{translation_model}"\n',
        encoding="utf-8",
    )
    runner = CliRunner()
    listed = runner.invoke(app, ["models", "list", "--config", str(cfg_path)])
    checked = runner.invoke(
        app,
        [
            "languages", "check", "--source", "ja", "--target", "id",
            "--config", str(cfg_path),
        ],
    )
    assert listed.exit_code == 0
    assert json.loads(listed.stdout)[0]["metadata_status"] == "declared"
    assert checked.exit_code == 0
    assert json.loads(checked.stdout)["overall"] == "unknown"


def test_languages_check_rejects_unsupported_with_exit_code(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from subforge.cli.app import app

    cfg_path = tmp_path / "config.toml"
    asr_dir = tmp_path / "asr"
    translation_model = tmp_path / "translation.gguf"
    _manifest(
        asr_dir,
        task="asr",
        runtime="faster-whisper",
        supported_source_languages=["ja"],
    )
    translation_model.write_bytes(b"local")
    (tmp_path / "translation.gguf.subforge.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "model_id": "translator",
                "task": "translation",
                "runtime": "llama-cpp",
                "supported_target_languages": ["id"],
            }
        ),
        encoding="utf-8",
    )
    cfg_path.write_text(
        f'[asr]\nmodel = "{asr_dir}"\n'
        f'[translation]\nmodel_path = "{translation_model}"\n',
        encoding="utf-8",
    )
    result = CliRunner().invoke(
        app,
        [
            "languages", "check", "--source", "ko", "--target", "id",
            "--config", str(cfg_path),
        ],
    )
    assert result.exit_code == 6
    assert json.loads(result.stdout)["overall"] == "unsupported"
