"""The verbs that drive fuzz and probcli."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from punt_zspec.cli.app import (
    TEX_ARG,
    app,
    echo_prob_report,
    unwrap,
)


@app.command()
def check(
    file: Annotated[Path, TEX_ARG],
) -> None:
    """Type-check a Z specification with fuzz."""
    from punt_zspec.commands.check import CheckCommand

    fuzz = unwrap(CheckCommand().run(file))
    if fuzz.ok:
        typer.echo(f"fuzz: {file.name} OK")
        return
    typer.echo(f"fuzz: {file.name} FAIL", err=True)
    for e in fuzz.errors:
        typer.echo(f"  {e.line}:{e.column}: {e.message}", err=True)
    raise typer.Exit(1)


@app.command()
def test(
    file: Annotated[Path, TEX_ARG],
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
    report = unwrap(TestCommand().run(file, options))
    echo_prob_report(report)


@app.command()
def animate(
    file: Annotated[Path, TEX_ARG],
    steps: Annotated[int, typer.Option("--steps", "-n", help="Animation steps")] = 20,
    setsize: Annotated[
        int, typer.Option("--setsize", "-s", help="Default set size")
    ] = 2,
) -> None:
    """Animate a Z specification with probcli."""
    from punt_zspec.commands.animate import AnimateCommand
    from punt_zspec.options import AnimateOptions

    options = AnimateOptions(steps=steps, setsize=setsize)
    report = unwrap(AnimateCommand().run(file, options))
    echo_prob_report(report)


@app.command(name="model-check")
def model_check(
    file: Annotated[Path, TEX_ARG],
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
    report = unwrap(ModelCheckCommand().run(file, options))
    echo_prob_report(report)


@app.command()
def verify(
    file: Annotated[Path, TEX_ARG],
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

    report = unwrap(VerifyCommand().run(file, record=record))
    if as_json:
        typer.echo(json.dumps(report.to_dict(), indent=2))
    else:
        typer.echo(report.render(), err=not report.ok)
    if report.verdict is Verdict.header_invalid:
        raise typer.Exit(2)
    if not report.ok:
        raise typer.Exit(1)
