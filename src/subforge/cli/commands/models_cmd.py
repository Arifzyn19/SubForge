from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from subforge.cli.render import print_error, print_json
from subforge.config.loader import load_config
from subforge.domain.errors import SubforgeError
from subforge.models.registry import configured_models

app = typer.Typer(help="Inspect locally configured model capabilities.")
ConfigOption = Annotated[Path | None, typer.Option("--config", "-c")]


@app.command("list")
def list_models(config: ConfigOption = None) -> None:
    """List configured local ASR and translation models."""
    try:
        models = configured_models(load_config(config_path=config))
        print_json([model.to_dict() for model in models])
    except SubforgeError as error:
        print_error(str(error))
        raise typer.Exit(code=error.exit_code) from error

@app.command("inspect")
def inspect_model(
    model_id: Annotated[
        str | None, typer.Argument(help="Configured model ID or path basename.")
    ] = None,
    config: ConfigOption = None,
) -> None:
    """Show metadata and availability for configured local models."""
    try:
        models = configured_models(load_config(config_path=config))
        if model_id is not None:
            models = [model for model in models if model.model_id == model_id]
            if not models:
                print_error(f"No configured model found: {model_id}")
                raise typer.Exit(code=6)
        print_json([model.to_dict() for model in models])
    except SubforgeError as error:
        print_error(str(error))
        raise typer.Exit(code=error.exit_code) from error
