from __future__ import annotations

import typer

from subforge import __version__
from subforge.cli.commands.config_cmd import app as config_app
from subforge.cli.commands.export_cmd import export as export_command
from subforge.cli.commands.jobs_cmd import app as jobs_app
from subforge.cli.commands.languages_cmd import app as languages_app
from subforge.cli.commands.models_cmd import app as models_app
from subforge.cli.commands.providers_cmd import app as providers_app
from subforge.cli.render import console, print_error
from subforge.domain.errors import SubforgeError

app = typer.Typer(
    name="subforge",
    help="SubForge CLI — local-first subtitle transcription and contextual translation.",
    no_args_is_help=True,
    add_completion=False,
)

app.add_typer(config_app, name="config")
app.command("export")(export_command)
app.add_typer(jobs_app, name="jobs")
app.add_typer(models_app, name="models")
app.add_typer(languages_app, name="languages")
app.add_typer(providers_app, name="providers")


def version_callback(value: bool) -> None:
    if value:
        console.print(f"subforge {__version__}")
        raise typer.Exit(code=0)


@app.callback()
def main_callback(
    version: bool = typer.Option(
        False,
        "--version",
        "-V",
        help="Show version and exit.",
        callback=version_callback,
        is_eager=True,
    ),
) -> None:
    """SubForge CLI."""


@app.command("version")
def version_command() -> None:
    """Show version."""
    console.print(f"subforge {__version__}")


def main() -> None:
    try:
        app()
    except SubforgeError as e:
        print_error(str(e))
        raise SystemExit(e.exit_code) from e
    except KeyboardInterrupt:
        print_error("Interrupted")
        raise SystemExit(7) from None


if __name__ == "__main__":
    main()
