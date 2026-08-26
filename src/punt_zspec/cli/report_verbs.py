"""The verbs that read and persist reports beside a spec."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from punt_zspec.cli.app import REPORT_OPT, TEX_ARG, app, read_report, unwrap


@app.command()
def report(
    file: Annotated[Path, TEX_ARG],
) -> None:
    """Load and display an existing report."""
    from punt_zspec.commands.report import ReportCommand

    loaded = unwrap(ReportCommand().run(file))
    typer.echo(json.dumps(loaded.to_dict(), indent=2))


@app.command()
def partition(
    file: Annotated[Path, TEX_ARG],
    report: Annotated[str, REPORT_OPT] = "-",
) -> None:
    """Validate and persist an authored TTF partition report."""
    from punt_zspec.commands.partition import PartitionCommand

    raw = read_report(report)
    typer.echo(str(unwrap(PartitionCommand().run(file, raw)).path))


@app.command()
def audit(
    file: Annotated[Path, TEX_ARG],
    report: Annotated[str, REPORT_OPT] = "-",
) -> None:
    """Validate and persist an authored test-coverage audit report."""
    from punt_zspec.commands.audit import AuditCommand

    raw = read_report(report)
    typer.echo(str(unwrap(AuditCommand().run(file, raw)).path))
