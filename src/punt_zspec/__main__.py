"""Typer CLI for punt-zspec."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer

from punt_zspec import __version__

if TYPE_CHECKING:
    from punt_zspec.commands.result import CommandResult, JsonObject
    from punt_zspec.types import (
        EnablementReport,
        ProbReport,
    )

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


_TEX_ARG = typer.Argument(
    help="Path to .tex Z spec", exists=True, file_okay=True, dir_okay=False
)

_TOML_ARG = typer.Argument(
    help="Path to manifest.toml", exists=True, file_okay=True, dir_okay=False
)

_REPORT_OPT = typer.Option("--report", help="Report JSON file, or - for stdin")


def _read_report(report: str) -> str:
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


def _unwrap[PayloadT: JsonObject](result: CommandResult[PayloadT]) -> PayloadT:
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


def _echo_prob_report(report: ProbReport) -> None:
    """Print a probcli report and exit 1 when it is not ok.

    ``ok`` is decided in the engine, so all three probcli verbs answer with the
    same document and the same exit status; only the run that produced it
    differs.
    """
    typer.echo(json.dumps(report.to_dict(), indent=2))
    if not report.ok:
        raise typer.Exit(1)


@app.command()
def check(
    file: Annotated[Path, _TEX_ARG],
) -> None:
    """Type-check a Z specification with fuzz."""
    from punt_zspec.commands.check import CheckCommand

    fuzz = _unwrap(CheckCommand().run(file))
    if fuzz.ok:
        typer.echo(f"fuzz: {file.name} OK")
        return
    typer.echo(f"fuzz: {file.name} FAIL", err=True)
    for e in fuzz.errors:
        typer.echo(f"  {e.line}:{e.column}: {e.message}", err=True)
    raise typer.Exit(1)


@app.command()
def test(
    file: Annotated[Path, _TEX_ARG],
    setsize: Annotated[
        int, typer.Option("--setsize", "-s", help="Default set size")
    ] = 2,
    max_ops: Annotated[int, typer.Option("--max-ops", help="Max operations")] = 1000,
    max_inits: Annotated[
        int, typer.Option("--max-inits", help="Max initialisations")
    ] = 50,
    timeout: Annotated[
        int, typer.Option("--timeout", "-t", help="Timeout in ms")
    ] = 30000,
) -> None:
    """Run full probcli test suite and save report."""
    from punt_zspec.commands.test import TestCommand
    from punt_zspec.options import ProbOptions

    options = ProbOptions(
        setsize=setsize, max_ops=max_ops, max_inits=max_inits, timeout_ms=timeout
    )
    report = _unwrap(TestCommand().run(file, options))
    _echo_prob_report(report)


@app.command()
def animate(
    file: Annotated[Path, _TEX_ARG],
    steps: Annotated[int, typer.Option("--steps", "-n", help="Animation steps")] = 20,
    setsize: Annotated[
        int, typer.Option("--setsize", "-s", help="Default set size")
    ] = 2,
) -> None:
    """Animate a Z specification with probcli."""
    from punt_zspec.commands.animate import AnimateCommand
    from punt_zspec.options import AnimateOptions

    options = AnimateOptions(steps=steps, setsize=setsize)
    report = _unwrap(AnimateCommand().run(file, options))
    _echo_prob_report(report)


@app.command(name="model-check")
def model_check(
    file: Annotated[Path, _TEX_ARG],
    setsize: Annotated[
        int, typer.Option("--setsize", "-s", help="Default set size")
    ] = 2,
    max_ops: Annotated[int, typer.Option("--max-ops", help="Max operations")] = 1000,
    max_inits: Annotated[
        int, typer.Option("--max-inits", help="Max initialisations")
    ] = 50,
    timeout: Annotated[
        int, typer.Option("--timeout", "-t", help="Timeout in ms")
    ] = 30000,
) -> None:
    """Model-check a Z specification with probcli."""
    from punt_zspec.commands.model_check import ModelCheckCommand
    from punt_zspec.options import ProbOptions

    options = ProbOptions(
        setsize=setsize, max_ops=max_ops, max_inits=max_inits, timeout_ms=timeout
    )
    report = _unwrap(ModelCheckCommand().run(file, options))
    _echo_prob_report(report)


@app.command()
def verify(
    file: Annotated[Path, _TEX_ARG],
    record: Annotated[
        bool,
        typer.Option("--record", help="Rewrite the certified: line with fresh counts"),
    ] = False,
    as_json: Annotated[
        bool, typer.Option("--json", help="Emit the verdict as JSON")
    ] = False,
) -> None:
    """Re-run a spec's recorded certification and check what its header claims.

    Exit 0 when the run agrees with the header, 1 when it does not or the run
    itself failed, and 2 when the header cannot be read — three answers,
    because "this spec no longer matches its claim" and "this spec never made
    one" call for different things from whoever is reading.
    """
    from punt_zspec.commands.verify import VerifyCommand
    from punt_zspec.verification import Verdict

    report = _unwrap(VerifyCommand().run(file, record=record))
    if as_json:
        typer.echo(json.dumps(report.to_dict(), indent=2))
    else:
        typer.echo(report.render(), err=not report.ok)
    if report.verdict is Verdict.header_invalid:
        raise typer.Exit(2)
    if not report.ok:
        raise typer.Exit(1)


@app.command()
def report(
    file: Annotated[Path, _TEX_ARG],
) -> None:
    """Load and display an existing report."""
    from punt_zspec.commands.report import ReportCommand

    loaded = _unwrap(ReportCommand().run(file))
    typer.echo(json.dumps(loaded.to_dict(), indent=2))


@app.command()
def partition(
    file: Annotated[Path, _TEX_ARG],
    report: Annotated[str, _REPORT_OPT] = "-",
) -> None:
    """Validate and persist an authored TTF partition report."""
    from punt_zspec.commands.partition import PartitionCommand

    raw = _read_report(report)
    typer.echo(str(_unwrap(PartitionCommand().run(file, raw)).path))


@app.command()
def audit(
    file: Annotated[Path, _TEX_ARG],
    report: Annotated[str, _REPORT_OPT] = "-",
) -> None:
    """Validate and persist an authored test-coverage audit report."""
    from punt_zspec.commands.audit import AuditCommand

    raw = _read_report(report)
    typer.echo(str(_unwrap(AuditCommand().run(file, raw)).path))


@app.command()
def show(
    file: Annotated[Path, _TEX_ARG],
) -> None:
    """Display a Z specification and its reports in lux."""
    from punt_zspec.commands.show import ShowCommand
    from punt_zspec.display import LuxDisplay
    from punt_zspec.scenes import spec_scene

    result = ShowCommand(build=spec_scene, display=LuxDisplay()).run(file)
    _unwrap(result)
    typer.echo(result.to_json())


@app.command()
def browse(
    manifest: Annotated[Path, _TOML_ARG],
) -> None:
    """Open a Z spec collection in the tutorial browser."""
    from punt_zspec.commands.browse import BrowseCommand
    from punt_zspec.display import LuxDisplay
    from punt_zspec.scenes import collection_scene

    result = BrowseCommand(build=collection_scene, display=LuxDisplay()).run(manifest)
    _unwrap(result)
    typer.echo(result.to_json())


@app.command()
def pick(
    directory: Annotated[
        Path,
        typer.Argument(
            help="Directory to search for .tex Z specs",
            exists=True,
            file_okay=False,
            dir_okay=True,
        ),
    ] = Path(),
) -> None:
    """Discover a directory's Z specs and display them in a picker."""
    from punt_zspec.browser import build_spec_picker
    from punt_zspec.commands.picker import PickerCommand
    from punt_zspec.display import LuxDisplay

    # build_spec_picker matches PickerSceneBuilder(specs, root) — pass it directly.
    result = PickerCommand(build=build_spec_picker, display=LuxDisplay()).run(directory)
    _unwrap(result)
    typer.echo(result.to_json())


@app.command()
def doctor() -> None:
    """Check Z specification environment health."""
    from punt_zspec.commands.doctor import DoctorCommand

    health = DoctorCommand().run().unwrap()
    typer.echo(f"z-spec {health.version}")
    fuzz_status = f"OK ({health.fuzz})" if health.fuzz else "NOT FOUND"
    prob_status = f"OK ({health.probcli})" if health.probcli else "NOT FOUND"
    typer.echo(f"  fuzz:    {fuzz_status}")
    typer.echo(f"  probcli: {prob_status}")

    if not health.healthy:
        raise typer.Exit(1)


_DIR_ARG = typer.Argument(
    help="Directory inside the repository to change",
    exists=True,
    file_okay=False,
    dir_okay=True,
)


def _echo_enablement(result: CommandResult[EnablementReport]) -> None:
    """Print an enablement outcome, or exit 1 with the failure on stderr.

    Shared by both verbs so either renders identically (§2.14); the report
    owns the wording.
    """
    typer.echo(_unwrap(result).render())


@app.command()
def enable(
    directory: Annotated[Path, _DIR_ARG] = Path(),
) -> None:
    """Turn z-spec on in this repository."""
    from punt_zspec.commands.enable import EnableCommand

    _echo_enablement(EnableCommand().run(directory))


@app.command()
def disable(
    directory: Annotated[Path, _DIR_ARG] = Path(),
) -> None:
    """Turn z-spec off in this repository, leaving its files dormant."""
    from punt_zspec.commands.disable import DisableCommand

    _echo_enablement(DisableCommand().run(directory))


@app.command()
def mcp() -> None:
    """Start the MCP server (stdio transport)."""
    from punt_zspec.server import mcp as mcp_server

    mcp_server.run(transport="stdio")


if __name__ == "__main__":
    app()
