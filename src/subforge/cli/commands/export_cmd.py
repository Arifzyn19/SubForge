from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from subforge.application.export import ExportFormat, export_job
from subforge.cli.render import print_error, print_json
from subforge.config.loader import load_config
from subforge.domain.errors import SubforgeError
from subforge.persistence.sqlite import SQLiteStore

ConfigOption = Annotated[Path | None, typer.Option("--config", "-c")]


def export(
    job_id: Annotated[str, typer.Argument(help="Completed job ID.")],
    config: ConfigOption = None,
    output_dir: Annotated[
        Path | None, typer.Option("--output-dir", "-o", help="Export destination directory.")
    ] = None,
    formats: Annotated[
        str,
        typer.Option("--formats", help="Comma-separated formats: srt,ass,vtt,json."),
    ] = "srt",
    bilingual: Annotated[
        bool, typer.Option("--bilingual/--no-bilingual", help="Also export source/first-target."),
    ] = False,
) -> None:
    try:
        selected: list[ExportFormat] = []
        for value in formats.split(","):
            value = value.strip().lower()
            if not value:
                continue
            if value not in {"srt", "ass", "vtt", "json"}:
                raise ValueError(f"Unsupported export format: {value}")
            selected.append(value)
        cfg = load_config(config_path=config)
        paths = export_job(
            SQLiteStore(cfg.resolved_state_db()),
            job_id,
            output_dir=output_dir,
            formats=selected,
            bilingual=bilingual,
        )
        print_json({"job_id": job_id, "files": [str(path) for path in paths]})
    except SubforgeError as error:
        print_error(str(error))
        raise typer.Exit(code=error.exit_code) from error
    except (OSError, ValueError) as error:
        print_error(str(error))
        raise typer.Exit(code=2) from error
