from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

import typer

from subforge.application.jobs import run_job
from subforge.cli.render import print_error, print_json
from subforge.config.loader import load_config
from subforge.context.glossary import load_glossary
from subforge.domain.errors import JobError, SubforgeError
from subforge.persistence.sqlite import SQLiteStore

app = typer.Typer(help="Create and inspect transcription jobs.")
ConfigOption = Annotated[Path | None, typer.Option("--config", "-c")]


@app.command("run")
def run(
    input_path: Annotated[Path, typer.Argument(help="Local media file to process.")],
    config: ConfigOption = None,
    output_dir: Annotated[
        Path | None,
        typer.Option("--output-dir", "-o", help="Subtitle output directory."),
    ] = None,
    subtitle_format: Annotated[
        Literal["srt", "vtt", "ass", "json"],
        typer.Option("--format", help="Subtitle output format."),
    ] = "srt",
    translate: Annotated[
        bool,
        typer.Option("--translate/--no-translate", help="Run configured local translation."),
    ] = False,
    glossary_path: Annotated[
        Path | None,
        typer.Option("--glossary", help="Optional JSON or CSV glossary."),
    ] = None,
    overwrite: Annotated[
        bool,
        typer.Option("--overwrite/--no-overwrite", help="Replace an existing subtitle output."),
    ] = False,
    resume: Annotated[
        str | None,
        typer.Option("--resume", help="Resume this failed/interrupted job ID."),
    ] = None,
    source_language: Annotated[
        str | None,
        typer.Option(
            "--source-language",
            help="Source language code or auto; required if embedded subtitle language is unknown.",
        ),
    ] = None,
    embedded_subtitle_stream: Annotated[
        int | None,
        typer.Option(
            "--embedded-subtitle-stream",
            min=0,
            help="Import this embedded subtitle stream index instead of running ASR.",
        ),
    ] = None,
    target_languages: Annotated[
        str | None,
        typer.Option("--target-languages", help="Comma-separated target language tags."),
    ] = None,
    retry_targets: Annotated[
        str | None,
        typer.Option("--retry-targets", help="Retry only these failed target languages."),
    ] = None,
    bilingual: Annotated[
        bool | None,
        typer.Option("--bilingual/--no-bilingual", help="Include source and translation."),
    ] = None,
    bilingual_order: Annotated[
        Literal["source-first", "translation-first"] | None,
        typer.Option("--bilingual-order", help="Order of bilingual subtitle lines."),
    ] = None,
    profile: Annotated[
        Literal["natural", "literal", "anime-dialogue", "formal", "casual", "documentary"]
        | None,
        typer.Option("--profile", help="Built-in translation style profile."),
    ] = None,
) -> None:
    """Probe, extract, transcribe, format and persist one local media job."""
    try:
        cfg = load_config(config_path=config)
        subtitle_updates = {}
        if bilingual is not None:
            subtitle_updates["bilingual"] = bilingual
        if bilingual_order is not None:
            subtitle_updates["bilingual_order"] = bilingual_order
        if subtitle_updates:
            cfg = cfg.model_copy(
                update={
                    "subtitle": cfg.subtitle.model_copy(update=subtitle_updates)
                }
            )
        if profile is not None:
            settings = {
                "natural": ("natural", "adaptive", True),
                "literal": ("literal", "adaptive", False),
                "anime-dialogue": ("anime dialogue", "informal", True),
                "formal": ("formal", "formal", True),
                "casual": ("casual", "informal", True),
                "documentary": ("documentary", "formal", False),
            }[profile]
            cfg = cfg.model_copy(
                update={
                    "translation": cfg.translation.model_copy(
                        update={
                            "profile": cfg.translation.profile.model_copy(
                                update={
                                    "name": settings[0],
                                    "tone": settings[0],
                                    "formality": settings[1],
                                    "subtitle_concise": settings[2],
                                }
                            )
                        }
                    )
                }
            )
        glossary = load_glossary(glossary_path) if glossary_path else None
        destination = output_dir or (Path.cwd() / "subtitles")
        record = run_job(
            input_path,
            cfg,
            output_dir=destination,
            subtitle_format=subtitle_format,
            translate=translate,
            glossary=glossary,
            overwrite=overwrite or retry_targets is not None,
            resume_job_id=resume,
            source_language=source_language,
            embedded_subtitle_stream=embedded_subtitle_stream,
            target_languages=(
                [language.strip() for language in target_languages.split(",")]
                if target_languages is not None
                else None
            ),
            retry_targets=(
                [language.strip() for language in retry_targets.split(",")]
                if retry_targets is not None
                else None
            ),
            glossary_path=glossary_path,
        )
        print_json(
            {
                "job_id": record.id,
                "status": record.status,
                "output_dir": record.output_dir,
                "state_db": str(cfg.resolved_state_db()),
            }
        )
    except SubforgeError as e:
        print_error(str(e))
        raise typer.Exit(code=e.exit_code) from e
    except (OSError, ValueError) as e:
        print_error(str(e))
        raise typer.Exit(code=2) from e
    except Exception as e:
        print_error(f"Job failed: {e}")
        raise typer.Exit(code=1) from e


@app.command("list")
def list_jobs(
    config: ConfigOption = None,
    limit: Annotated[int, typer.Option("--limit", min=1, max=1000)] = 100,
) -> None:
    """List persisted jobs, newest first."""
    try:
        cfg = load_config(config_path=config)
        store = SQLiteStore(cfg.resolved_state_db())
        print_json([job.model_dump(mode="json") for job in store.list_jobs(limit=limit)])
    except SubforgeError as e:
        print_error(str(e))
        raise typer.Exit(code=e.exit_code) from e
    except OSError as e:
        print_error(str(e))
        raise typer.Exit(code=2) from e


@app.command("show")
def show_job(
    job_id: Annotated[str, typer.Argument(help="Persisted job ID.")],
    config: ConfigOption = None,
) -> None:
    """Show job status, stage history and artifact metadata."""
    try:
        cfg = load_config(config_path=config)
        store = SQLiteStore(cfg.resolved_state_db())
        job = store.get_job(job_id)
        if job is None:
            raise JobError(f"Unknown job ID: {job_id}")
        print_json(
            {
                "job": job.model_dump(mode="json"),
                "stages": [stage.model_dump(mode="json") for stage in store.list_stages(job_id)],
                "artifacts": [
                    artifact.model_dump(mode="json")
                    for artifact in store.list_artifacts(job_id)
                ],
            }
        )
    except SubforgeError as e:
        print_error(str(e))
        raise typer.Exit(code=e.exit_code) from e
    except OSError as e:
        print_error(str(e))
        raise typer.Exit(code=2) from e


@app.command("cancel")
def cancel_job(
    job_id: Annotated[str, typer.Argument(help="Queued or running job ID.")],
    config: ConfigOption = None,
) -> None:
    """Mark a queued or running job cancelled."""
    try:
        cfg = load_config(config_path=config)
        SQLiteStore(cfg.resolved_state_db()).cancel_job(job_id)
        print_json({"job_id": job_id, "status": "cancelled"})
    except SubforgeError as e:
        print_error(str(e))
        raise typer.Exit(code=e.exit_code) from e
    except OSError as e:
        print_error(str(e))
        raise typer.Exit(code=2) from e
