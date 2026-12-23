from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from subforge import __version__
from subforge.cli.app import app

runner = CliRunner()


def test_version_command() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert __version__ in result.stdout


def test_version_option() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.stdout


def test_config_show_defaults() -> None:
    result = runner.invoke(app, ["config", "show"])
    assert result.exit_code == 0
    data = json.loads(result.stdout)
    assert data["app"]["log_level"] == "INFO"
    assert data["translation"]["target_language"] == "id"


def test_config_validate_ok(tmp_path: Path) -> None:
    cfg = tmp_path / "ok.toml"
    cfg.write_text('[app]\nlog_level = "INFO"\n', encoding="utf-8")
    result = runner.invoke(app, ["config", "validate", "--config", str(cfg)])
    assert result.exit_code == 0
    data = json.loads(result.stdout)
    assert data["app"]["log_level"] == "INFO"


def test_config_validate_invalid(tmp_path: Path) -> None:
    cfg = tmp_path / "bad.toml"
    cfg.write_text("[subtitle]\nmax_lines = 0\n", encoding="utf-8")
    result = runner.invoke(app, ["config", "validate", "--config", str(cfg)])
    assert result.exit_code == 2
    assert "Error" in result.output
