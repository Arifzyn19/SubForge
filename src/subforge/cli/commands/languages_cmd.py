from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

import typer

from subforge.cli.render import print_error, print_json
from subforge.config.loader import load_config
from subforge.domain.errors import SubforgeError
from subforge.models.registry import (
    check_language_support,
    configured_models,
    normalize_language_tag,
)

app = typer.Typer(help="Check explicitly declared model language capabilities.")
ConfigOption = Annotated[Path | None, typer.Option("--config", "-c")]


@app.command("list")
def list_languages(
    config: ConfigOption = None,
    task: Annotated[
        Literal["asr", "translation"] | None,
        typer.Option("--task", help="Filter by model task."),
    ] = None,
) -> None:
    """List languages declared by local model manifests."""
    try:
        models = configured_models(load_config(config_path=config))
        if task is not None:
            models = [model for model in models if model.task == task]
        print_json(
            [
                {
                    "task": model.task,
                    "model_id": model.model_id,
                    "source_languages": model.supported_source_languages,
                    "target_languages": model.supported_target_languages,
                    "language_detection": model.supports_language_detection,
                    "metadata_status": model.metadata_status,
                }
                for model in models
            ]
        )
    except SubforgeError as error:
        print_error(str(error))
        raise typer.Exit(code=error.exit_code) from error


@app.command("check")
def check_languages(
    source: Annotated[str, typer.Option("--source", help="Source tag or 'auto'.")],
    target: Annotated[str, typer.Option("--target", help="Target language tag.")],
    config: ConfigOption = None,
) -> None:
    """Report supported, unsupported or unknown from local metadata."""
    try:
        if source.strip().lower() != "auto":
            source = normalize_language_tag(source)
        target = normalize_language_tag(target)
        models = configured_models(load_config(config_path=config))
        result = check_language_support(models, source=source, target=target)
        print_json(result)
        if result["overall"] == "unsupported":
            raise typer.Exit(code=6)
    except SubforgeError as error:
        print_error(str(error))
        raise typer.Exit(code=error.exit_code) from error
