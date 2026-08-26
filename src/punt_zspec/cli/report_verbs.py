"""The verbs that read and persist reports beside a spec."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, final

import typer

from punt_zspec.cli.app import REPORT_OPT, TEX_ARG, Surface, app

__all__ = ["ReportVerbs"]


@final
class ReportVerbs:
    """The verbs that read and persist reports beside a spec.

    A namespace over the verbs, not an object: each is registered on ``app`` as
    the class body is evaluated, and grouping them is what keeps a family's
    verbs together as the CLI grows.
    """

    @staticmethod
    @app.command()
    def report(
        file: Annotated[Path, TEX_ARG],
    ) -> None:
        """Load and display an existing report."""
        from punt_zspec.commands.report import ReportCommand

        loaded = Surface.unwrap(ReportCommand().run(file))
        typer.echo(json.dumps(loaded.to_dict(), indent=2))

    @staticmethod
    @app.command()
    def partition(
        file: Annotated[Path, TEX_ARG],
        report: Annotated[str, REPORT_OPT] = "-",
    ) -> None:
        """Validate and persist an authored TTF partition report."""
        from punt_zspec.commands.partition import PartitionCommand

        raw = Surface.read_report(report)
        typer.echo(str(Surface.unwrap(PartitionCommand().run(file, raw)).path))

    @staticmethod
    @app.command()
    def audit(
        file: Annotated[Path, TEX_ARG],
        report: Annotated[str, REPORT_OPT] = "-",
    ) -> None:
        """Validate and persist an authored test-coverage audit report."""
        from punt_zspec.commands.audit import AuditCommand

        raw = Surface.read_report(report)
        typer.echo(str(Surface.unwrap(AuditCommand().run(file, raw)).path))
