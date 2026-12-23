from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated

import typer

from subforge.cli.render import print_error, print_json
from subforge.config.loader import load_config
from subforge.domain.errors import SubforgeError
from subforge.engines.translation.models import (
    TranslationContext,
    TranslationOptions,
    TranslationUnit,
)

app = typer.Typer(help="Inspect and test explicitly configured OpenAI-compatible endpoints.")
ConfigOption = Annotated[Path | None, typer.Option("--config", "-c")]


@app.command("list")
def list_providers(config: ConfigOption = None) -> None:
    try:
        cfg = load_config(config_path=config)
        print_json(
            [
                {
                    "id": provider_id,
                    "name": provider.name,
                    "base_url": provider.base_url,
                    "model": provider.model,
                    "enabled": provider.enabled,
                    "auth_configured": not provider.api_key_env
                    or bool(os.environ.get(provider.api_key_env)),
                }
                for provider_id, provider in cfg.llm.providers.items()
            ]
        )
    except SubforgeError as error:
        print_error(str(error))
        raise typer.Exit(code=error.exit_code) from error


@app.command("test")
def test_provider(
    provider_id: Annotated[str, typer.Argument(help="Configured provider ID.")],
    config: ConfigOption = None,
) -> None:
    """Send one tiny translation request to the selected endpoint."""
    try:
        cfg = load_config(config_path=config)
        provider = cfg.llm.providers.get(provider_id)
        if provider is None:
            raise typer.BadParameter(f"Unknown provider: {provider_id}")
        if not provider.enabled:
            raise typer.BadParameter(f"Provider is disabled: {provider_id}")
        typer.echo(
            f"Sending sample subtitle text to {provider.base_url} (model {provider.model}).",
            err=True,
        )
        from subforge.engines.translation.openai_compatible import (
            OpenAICompatibleTranslationEngine,
        )

        results = OpenAICompatibleTranslationEngine(provider).translate(
            [
                TranslationUnit(
                    unit_id="provider-test",
                    segment_ids=["provider-test"],
                    start_ms=0,
                    end_ms=1000,
                    source_text="Good morning.",
                )
            ],
            TranslationContext(source_language="en", target_language="id"),
            TranslationOptions(max_retries=0),
        )
        if (
            len(results) != 1
            or results[0].unit_id != "provider-test"
            or not results[0].translated_text.strip()
        ):
            raise typer.BadParameter("Provider returned an invalid translation result")
        print_json(
            {
                "provider": provider_id,
                "ok": True,
                "sample_translation": results[0].translated_text,
            }
        )
    except SubforgeError as error:
        print_error(str(error))
        raise typer.Exit(code=error.exit_code) from error
    except typer.BadParameter as error:
        print_error(str(error))
        raise typer.Exit(code=2) from error
