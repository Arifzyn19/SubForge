from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from subforge.cli.render import print_error, print_json
from subforge.config.loader import load_config
from subforge.domain.errors import SubforgeError

app = typer.Typer(help="Show and validate SubForge configuration.")

ConfigOption = Annotated[
    Path | None,
    typer.Option("--config", "-c", help="Path to TOML config file.", exists=False),
]


def _emit_config(config_path: Path | None) -> None:
    cfg = load_config(config_path=config_path)
    print_json(cfg.model_dump(mode="json"))


@app.command("show")
def show(config: ConfigOption = None) -> None:
    """Print effective configuration (defaults + file + env overrides)."""
    try:
        _emit_config(config)
    except SubforgeError as e:
        print_error(str(e))
        raise typer.Exit(code=e.exit_code) from e


@app.command("validate")
def validate(config: ConfigOption = None) -> None:
    """Validate configuration and exit non-zero on errors."""
    try:
        _emit_config(config)
    except SubforgeError as e:
        print_error(str(e))
        raise typer.Exit(code=e.exit_code) from e
