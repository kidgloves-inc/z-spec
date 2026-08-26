"""The Typer application and the pieces every verb shares.

The verb modules import ``app`` from here and decorate against it, so the
application object exists before any verb does and nothing imports in a circle.
``cli/__init__`` imports the verb modules for their registration side effects;
this module never imports them.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer

from punt_zspec import __version__

if TYPE_CHECKING:
    from punt_zspec.commands.result import CommandResult, JsonObject
    from punt_zspec.types import EnablementReport, ProbReport

__all__ = [
    "DIR_ARG",
    "REPORT_OPT",
    "TEX_ARG",
    "TOML_ARG",
    "app",
    "echo_enablement",
    "echo_prob_report",
    "read_report",
    "unwrap",
]

app = typer.Typer(
    name="z-spec",
    help="Z specification toolkit: type-check, model-check, and animate.",
    no_args_is_help=True,
    context_settings={"help_option_names": ["-h", "--help"]},
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"z-spec {__version__}")
        raise typer.Exit


@app.callback()
def main(
    version: Annotated[
        bool | None,
        typer.Option("--version", "-V", callback=_version_callback, is_eager=True),
    ] = None,
) -> None:
    """Z specification toolkit."""


TEX_ARG = typer.Argument(
    help="Path to .tex Z spec", exists=True, file_okay=True, dir_okay=False
)

TOML_ARG = typer.Argument(
    help="Path to manifest.toml", exists=True, file_okay=True, dir_okay=False
)

REPORT_OPT = typer.Option("--report", help="Report JSON file, or - for stdin")

DIR_ARG = typer.Argument(
    help="Directory inside the repository to change",
    exists=True,
    file_okay=False,
    dir_okay=True,
)


def read_report(report: str) -> str:
    """Read authored report JSON from stdin (``-``) or a file path.

    A missing or unreadable file exits 1 with a clean message, no traceback.
    """
    if report == "-":
        return sys.stdin.read()
    try:
        return Path(report).read_text("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        typer.echo(f"error: cannot read report: {exc}", err=True)
        raise typer.Exit(1) from exc


def unwrap[PayloadT: JsonObject](result: CommandResult[PayloadT]) -> PayloadT:
    """Return a command's payload, or print its failure and exit 1.

    Every verb rendered this the same way and worded it four different ways —
    with the hint, without it, with a trailing period, without the ``error:``
    prefix — so which remedy a user was offered depended on which verb had
    failed. One renderer, one wording, and a new verb inherits it.
    """
    error = result.error
    if error is None:
        return result.unwrap()
    hint = f" {error.hint}" if error.hint else ""
    typer.echo(f"error: {error.message}.{hint}", err=True)
    raise typer.Exit(1)


def echo_prob_report(report: ProbReport) -> None:
    """Print a probcli report and exit 1 when it is not ok.

    ``ok`` is decided in the engine, so all three probcli verbs answer with the
    same document and the same exit status; only the run that produced it
    differs.
    """
    typer.echo(json.dumps(report.to_dict(), indent=2))
    if not report.ok:
        raise typer.Exit(1)


def echo_enablement(result: CommandResult[EnablementReport]) -> None:
    """Print an enablement outcome, or exit 1 with the failure on stderr.

    Shared by both verbs so either renders identically (§2.14); the report
    owns the wording.
    """
    typer.echo(unwrap(result).render())
